"""Run with tools/start_trial.ps1. No LLM requests occur merely by opening the app."""
import json
import hashlib
import uuid

import pandas as pd
import streamlit as st

from classroom_quizzes import ClassroomQuizzes
from classroom_ui import instructor_view, sign_in, student_view
from quiz_builder_ui import render_quiz_builder
from study_guide_ui import render_quick_reference, render_study_guide
from study_tools import lecture_concepts
from practice_ui import render_practice
from lecture_workflow import PROJECT, read, render_guide
from trial_support import (csv_download, log_event, request_tutor, save_feedback,
                           source_ids, source_markdown,
                           prepare_lecture, tutor_error, tutor_message, retry_tutor_verification,
                           student_tutor_message)
from lecture_upload import ingest_upload
from lecture_worker import start_worker, worker_status
from lecture_quality import quiz_editorial_findings, external_content_findings
from provider_availability import current as provider_cooldown,message as cooldown_message
from teaching_editions import released_edition, teaching_artifacts
from tutor_rendering import EXPLANATION_MODES, TEACHING_MODES, without_student_prompt

st.set_page_config(page_title='SmartCampus · Learning trial', page_icon='🎓', layout='wide')
st.markdown('''<style>
.block-container {max-width: 1250px; padding-top: 2rem;}
[data-testid="stMetric"] {
    background: color-mix(in srgb, currentColor 7%, transparent);
    padding: 1rem;
    border-radius: 12px;
}
div[data-testid="stForm"] {border-radius: 14px;}
</style>''', unsafe_allow_html=True)

if 'trial_id' not in st.session_state:
    st.session_state.trial_id = uuid.uuid4().hex

classroom_store = ClassroomQuizzes()
classroom_actor = None
if classroom_store.enabled():
    classroom_token, classroom_actor = sign_in(classroom_store)
    with st.sidebar:
        if st.button('Sign out of classroom'):
            st.session_state.clear()
            st.rerun()
        destination = st.radio('Workspace', ['Classroom', 'Lecture workspace'])
        if classroom_actor['role'] == 'student':
            st.caption('Classroom has assigned quizzes and released grades. Lecture workspace has study guides, personal practice and the tutor.')
    if destination == 'Classroom':
        if classroom_actor['role'] == 'instructor':
            instructor_view(classroom_store, classroom_token)
        else:
            student_view(classroom_store, classroom_token)
        st.stop()
classroom_student = classroom_actor is not None and classroom_actor['role'] == 'student'

with st.sidebar:
    st.title('🎓 SmartCampus')
    st.caption('YOUR LECTURE WORKSPACE')
    uploaded = st.file_uploader('Upload a lecture', type=['pdf','pptx'], accept_multiple_files=False,
                               help='One PDF or PowerPoint lecture, up to 100 MB and 120 pages/slides.')
    st.caption('Upload another file to start studying different material. Each workspace uses only its active lecture.')
if uploaded is None:
    st.session_state.pop('workflow', None)
    st.session_state.pop('active_upload_hash', None)
    st.session_state.pop('active_study', None)
    st.title('What would you like to study?')
    st.write('Upload one lecture to create a study guide, try personal practice activities, and ask a tutor grounded in that material.')
    st.info('PDF and PPTX supported. Uploading reads the file locally; creating study materials or asking the tutor sends relevant content to Gemini.')
    st.stop()
file_hash = hashlib.sha256(uploaded.getvalue()).hexdigest()
if st.session_state.get('active_upload_hash') != file_hash:
    try:
        with st.spinner('Reading your lecture and preparing its original page images…'):
            candidate = ingest_upload(uploaded.name, uploaded.getvalue(), st.session_state.trial_id)
        st.session_state.workflow = candidate
        st.session_state.active_upload_hash = file_hash
        st.session_state.active_study = {'messages':[],
                                         'conversation_id':uuid.uuid4().hex}
    except Exception as error:
        st.error(str(error) if isinstance(error,ValueError) else
                 'This lecture could not be imported. For PowerPoint, try exporting to PDF and uploading that copy.')
        st.stop()
workflow = st.session_state.workflow
if not workflow.config.get('quality_policy'):
    st.info('A new edition adds source, quiz-answer and mathematical checks while keeping your saved materials.')
    if st.button('Prepare an edition with content checks'):
        st.session_state.workflow=ingest_upload(uploaded.name,uploaded.getvalue(),st.session_state.trial_id)
        st.session_state.active_study={'messages':[],'conversation_id':uuid.uuid4().hex}
        st.rerun()
workflow.state=read(workflow.root/'progress.json',workflow.state)
workflow.update_notes()
lecture_state = st.session_state.active_study
prefix = workflow.config['job_name'] + '_'
session = 'upload_chat_' + lecture_state['conversation_id']
approval = read(workflow.root / 'instructor_approval.json', {})
cooldown=provider_cooldown(workflow.config.get('model','gemini-3.5-flash-lite'))
materials = teaching_artifacts(workflow)
reviewed_edition = released_edition(workflow)
using_reviewed_edition = False
if reviewed_edition:
    using_reviewed_edition = st.sidebar.radio(
        'Study materials edition', ['Source-reviewed Qwen edition', 'Gemini workspace'],
        key=prefix + 'edition') == 'Source-reviewed Qwen edition'
    if using_reviewed_edition:
        materials.update(reviewed_edition)
        materials.pop('lecture_quiz_refined', None)
        approval = {}
quiz_record = materials.get('lecture_quiz_refined', materials.get('lecture_quiz', {}))
quiz_review_status = quiz_record.get('content_review', {}).get('status')
editorial_flags = any(quiz_editorial_findings(q) for q in quiz_record.get('parsed', {}).get('questions', []))



def show_source_picker(ids, key):
    ids = list(dict.fromkeys(s for s in ids if s in workflow.ns['PAGES']))
    if not ids:
        return
    with st.expander('View original source pages'):
        sid = st.selectbox('Choose cited page', ids, key=prefix+key,
                          format_func=lambda s, pages=workflow.ns['PAGES']: f"Page {pages[s]['page']}")
        page = workflow.ns['PAGES'][sid]
        st.image(page['image'], caption=f"Original lecture · page {page['page']}", width='stretch')


def create_materials():
    try:
        start_worker(workflow)
        st.rerun()
    except (RuntimeError,ValueError) as error:
        st.error(str(error))


@st.fragment(run_every=4)
def processing_progress():
    status=worker_status(workflow.root)
    if not status:return
    progress=read(workflow.root/'progress.json',{})
    done=progress.get('coverage',{}).get('processed_pages',0)
    chapters=sum(bool(c.get('parsed')) for c in progress.get('guide_chapters',{}).values())
    if status.get('state')=='running':
        if (progress.get('artifacts',{}).get('lecture_summary',{}).get('parsed') and
                not workflow.state['artifacts'].get('lecture_summary',{}).get('parsed')):
            st.rerun()
        st.info(status.get('message','Processing lecture…'))
        st.progress(done/max(1,workflow.doc['page_count']),text=f'{done}/{workflow.doc["page_count"]} pages saved · {chapters} chapters saved')
        st.caption('Processing continues in the background if you refresh or change tabs. Temporary failures retry automatically within the saved request budget.')
    elif st.session_state.get(prefix+'worker_update')!=status.get('updated_at'):
        st.session_state[prefix+'worker_update']=status.get('updated_at')
        st.rerun()
    elif status.get('state') in ['paused','review_required']:st.warning(status.get('message'))


with st.sidebar:
    st.caption(workflow.doc['name'])
    st.write(f"{workflow.doc['page_count']} pages · {workflow.doc['type'].upper()}")
    if workflow.doc.get('external_references'):
        st.caption('This lecture contains external links. Linked videos and web pages are not included in the study materials; only the uploaded pages are processed.')
    if approval:
        st.success('Guide and quiz reviewed by you')
    elif using_reviewed_edition:
        st.info('Source-reviewed Qwen materials · Lecturer approval is separate')
    elif not workflow.state['artifacts']:
        st.info('Lecture loaded · study materials not complete yet')
    else:
        st.info('Generated materials · awaiting content review')
    budget_display = st.empty()
    if cooldown:st.warning(cooldown_message(cooldown))
    st.caption('This is the local tutor allowance, separate from Google’s quota. Opening saved materials and grading ready quizzes use no API calls.')
    if st.button('Start a new conversation', width='stretch'):
        workflow.ns['HISTORY'].pop((session, workflow.doc['doc_id']), None)
        lecture_state['messages'] = []
        lecture_state.pop('pending_retry', None)
        lecture_state.pop('last_error', None)
        st.rerun()
    st.caption('One active lecture at a time. Uploading different material starts a fresh conversation and quiz attempt.')

st.title('Your lecture, ready to explore')
st.write('Study the guide, practise on your own, or ask questions about this uploaded lecture.')
tab_labels = ['Lecture summary', 'Study guide', 'Lecture & sources', 'Practice', 'Quiz', 'AI tutor']
if not classroom_student:
    tab_labels.append('Results & feedback')
summary_tab, guide_tab, source_tab, practice_tab, quiz_tab, tutor_tab, *result_tabs = st.tabs(tab_labels)

with summary_tab:
    st.subheader('Lecture at a glance')
    if classroom_student and classroom_store.catch_up_sections(classroom_token, file_hash):
        st.info('Catch-up for this lecture. Start with this summary, then use the study guide and practice.')
    st.caption('A short overview for quick revision. Open Study guide for detailed explanations and worked examples.')
    summary=materials.get('lecture_summary',{})
    if summary.get('parsed'):
        if workflow.config.get('summary_first') and worker_status(workflow.root).get('state') == 'running':
            st.caption('The overview covers the processed lecture. The study guide and quiz are still being prepared.')
        summary_display = source_markdown(summary['parsed']['body'],workflow)
        st.markdown(summary_display)
        for uncertainty in summary['parsed'].get('uncertainties',[]):st.warning(uncertainty)
        if summary.get('teaching_review'):
            st.caption(summary['teaching_review'])
        else:
            st.caption('Generated from the saved visual page notes. Instructor review remains a separate step.')
        show_source_picker(summary.get('source_ids',[]),'summary_source')
        st.download_button('Download lecture summary', summary_display, 'LECTURE_SUMMARY.md', 'text/markdown')
    elif not workflow.coverage()['processing_complete']:
        st.info('Prepare the lecture in Study guide first. The summary uses notes from every page.')
    else:
        st.info('Your lecture is processed. Create its short summary once; reopening it uses no API requests.')
        if st.button('Create / resume lecture summary',key=prefix+'summary',disabled=bool(cooldown) or worker_status(workflow.root).get('state')=='running'):
            from lecture_summary import build_summary
            try:
                with st.spinner('Summarising the whole lecture…'):
                    complete=build_summary(workflow)
                if complete:st.rerun()
                else:st.warning(tutor_error(workflow.state.get('last_processing_error',{}).get('warnings',[])))
            except (ValueError,RuntimeError) as error:st.warning(str(error))

with guide_tab:
    st.subheader('Whole-lecture study guide')
    processing_progress()
    st.caption('Your qualitative content review is recorded for this baseline.' if approval else 'Saved materials for the selected lecture; generation and review status are shown separately.')
    guide = materials.get('study_guide', {})
    if external_content_findings(guide):
        st.warning('Source review found a lecture simplification that needs clarification. Read the correction below alongside the generated guide.')
        for finding in external_content_findings(guide):
            st.markdown(source_markdown(finding.get('clarification',finding['reason']),workflow))
    if guide.get('teaching_review'):
        st.caption('Source correction: ' + guide['teaching_review'] + ' Instructor sign-off is pending.')
    elif guide.get('content_review'):
        if guide['content_review']['status']=='needs_review':
            st.warning('The full guide is generated, with flagged sections that need source review.' +
                       ('' if classroom_student else ' Inspect Source and content checks in Results & feedback.'))
        else:st.caption('Automated source checks passed. Instructor review is a separate step; these checks do not guarantee completeness.')
    text = render_guide(guide) if guide.get('parsed') else 'The full study guide will appear here once generation finishes.'
    if guide.get('parsed'):
        render_study_guide(workflow, text, prefix + 'guide')
        render_quick_reference(workflow, text, prefix + 'study_aids')
    else:
        st.markdown(text)
    if not guide.get('parsed'):
        st.info('Create your study materials to cover the lecture in ordered chapters, with explanations, worked examples and useful comparison tables.')
        _plan = workflow.plan()
        _chapters = sum(bool(c.get('parsed')) for c in workflow.state.get('guide_chapters',{}).values())
        if worker_status(workflow.root).get('state')!='running':
            st.caption(f"Pages processed: {workflow.coverage()['processed_pages']}/{workflow.doc['page_count']} · Study chapters saved: {_chapters}. Completed steps are reused when you resume.")
        if _chapters:
            st.warning('The guide is incomplete. Saved chapters below are a partial draft, not coverage of the full lecture yet.')
            with st.expander('Read completed chapters — partial draft'):
                partial = '\n\n'.join('### ' + chapter['parsed']['title'] + '\n\n' + chapter['parsed']['body']
                                      for chapter in workflow.state.get('guide_chapters', {}).values()
                                      if chapter.get('parsed'))
                render_study_guide(workflow, partial, prefix + 'partial_guide')
        if st.button('Create / resume study guide and quiz', type='primary', key=prefix+'prepare',
                     disabled=bool(cooldown) or worker_status(workflow.root).get('state')=='running'):
            create_materials()
    elif not quiz_record.get('parsed'):
        st.info('The guide is ready. The quiz still needs to finish.')
        if st.button('Finish quiz generation', key=prefix+'finish_quiz',disabled=bool(cooldown) or worker_status(workflow.root).get('state')=='running'):
            create_materials()
    elif workflow.config.get('quality_policy') and (quiz_review_status not in {'passed_automated_review', 'assistant_reviewed'} or editorial_flags):
        if not classroom_student:
            st.warning('The quiz is a saved draft with unfinished content checks. Inspect the review findings in Quiz.')
        if st.button('Resume quiz checks',key=prefix+'resume_quiz_checks',disabled=bool(cooldown) or worker_status(workflow.root).get('state')=='running'):
            create_materials()
    if workflow.state.get('last_processing_error') and worker_status(workflow.root).get('state')!='running':
        failure=workflow.state['last_processing_error']
        st.error(tutor_error(failure.get('warnings',[])))
        with st.expander('Last failed step'):
            st.write({'step':failure['task'],'model':failure.get('model'),
                      'source_pages':failure.get('source_ids',[])})
    if (workflow.root/'generation.lock').exists():
        st.info('This lecture is being processed. Completed pages and chapters are saved as it runs.')
        if st.button('Refresh saved progress',key=prefix+'refresh'):st.rerun()
    _coverage = read(workflow.root/'guide_coverage.json')
    if _coverage:
        with st.expander('Guide coverage and remaining uncertainty'):
            st.write(f"{_coverage['pages_accounted']}/{_coverage['total_pages']} pages accounted for across {_coverage['chapters']} study chapters; {_coverage['concepts_accounted']} extracted concepts mapped to guide headings.")
            st.caption(_coverage['limitation'])
            if guide.get('parsed',{}).get('uncertainties'):
                for uncertainty in guide['parsed']['uncertainties']:st.write('• '+uncertainty)
    show_source_picker(source_ids(text, workflow), 'guide_source')
    with st.expander('Source and teaching clarifications'):
        for note in read(PROJECT / 'notebook_review_notes.json', []):
            if any(s.startswith(workflow.doc['doc_id'] + ':') for s in note['source_ids']):
                st.markdown('**' + note['title'] + '**')
                st.markdown(source_markdown(note['explanation'] + ' ' + ' '.join(
                    '[' + s + ']' for s in note['source_ids']), workflow))
    guide_file = workflow.root / 'STUDY_GUIDE.md'
    if guide.get('teaching_review'):
        st.download_button('Download reviewed study guide', source_markdown(text, workflow),
                           'STUDY_GUIDE_REVIEWED.md', 'text/markdown')
    elif guide_file.exists():
        st.download_button('Download study guide', guide_file.read_bytes(), 'STUDY_GUIDE.md', 'text/markdown')

with source_tab:
    st.subheader('Original lecture and page notes')
    page_number = st.selectbox('Lecture page', range(1, workflow.doc['page_count'] + 1),
                               index=min(25,workflow.doc['page_count']-1), format_func=lambda n: f'Page {n}', key=prefix+'lecture_page')
    page = workflow.doc['pages'][page_number - 1]
    left, right = st.columns([1.2, 1])
    with left:
        st.image(page['image'], caption=f'Original page {page_number}', width='stretch')
    with right:
        note = workflow.page_notes.get(page['source_id'], {})
        st.markdown('#### Page explanation')
        st.markdown(source_markdown(note.get('summary') or page.get('text') or 'No generated page note yet. Inspect the original page image.', workflow))
        if note.get('uncertainties'):
            st.warning('; '.join(note['uncertainties']))
        with st.expander('Visual transcription'):
            st.caption('Model-derived search aid; use the original image to check formulas and diagrams.')
            st.markdown(source_markdown(note.get('visual_transcription') or 'No generated transcription yet.', workflow))
        with st.expander('Original extracted text'):
            st.text(page.get('text') or 'This page has no extractable text; inspect the image.')
    notes_file = workflow.root / 'LECTURE_NOTES.md'
    if notes_file.exists():
        st.download_button('Download full lecture notes', notes_file.read_bytes(), 'LECTURE_NOTES.md', 'text/markdown')

with practice_tab:
    concepts = lecture_concepts(workflow)
    if concepts:
        practice_state = lecture_state.setdefault('practice', {})
        history = st.session_state.setdefault('practice_seen_by_lecture', {})
        render_practice(workflow, prefix + 'practice', practice_state, history.setdefault(file_hash, set()),
                        concepts, show_source_picker)
    else:
        st.info('Prepare notes from this lecture to unlock personal practice.')
        if st.button('Prepare lecture notes', key=prefix+'prepare_practice',
                     disabled=bool(cooldown) or worker_status(workflow.root).get('state') == 'running'):
            create_materials()

with quiz_tab:
    if classroom_student:
        student_view(classroom_store, classroom_token, lecture_id=file_hash)
    elif classroom_actor is not None:
        render_quiz_builder(classroom_store, classroom_token, workflow=workflow, quiz_record=quiz_record,
                            source_picker=show_source_picker)
    else:
        st.info('Instructor-hosted quizzes are available when Classroom is set up.')

with tutor_tab:
    st.subheader('Ask your lecture tutor')
    st.caption('Get a short answer, a step-by-step explanation, or exam guidance. Open Practice to answer questions yourself.')
    for i, message in enumerate(lecture_state['messages']):
        with st.chat_message('user'):
            st.markdown(source_markdown(message['question'], workflow))
            st.caption(TEACHING_MODES.get(message['mode'], 'Earlier tutor mode'))
        with st.chat_message('assistant'):
            review=message.get('content_review') or {}
            if review and review.get('status')!='passed_automated_review':
                if review.get('status') == 'unverified':
                    st.warning('Gemini returned an answer. Verification is pending.')
                    if st.button('Retry verification', key=prefix + 'verify_' + message['generation_id'],
                                 disabled=bool(cooldown)):
                        try:
                            with st.spinner('Checking the saved answer against the lecture…'):
                                checked = retry_tutor_verification(workflow, message['generation_id'], session)
                            lecture_state['messages'][i] = tutor_message(checked, message['question'], message['mode'])
                            st.rerun()
                        except (ValueError, RuntimeError) as error:
                            st.warning(str(error))
                        except OSError:
                            st.warning('Verification could not finish. Your answer is still saved.')
                elif review.get('mode_verified') is False:
                    st.warning('This reply did not pass the teaching mode check.')
                else:
                    st.warning('This answer needs source or mathematical review. Check the cited original pages.')
                if message['mode'] in EXPLANATION_MODES:
                    for issue in review.get('audit',{}).get('issues',[]):st.caption(issue)
            answer_text = without_student_prompt(message['answer'])
            st.markdown(source_markdown(answer_text or 'Ask for an explanation of this topic.', workflow))
            if message['mode'] in EXPLANATION_MODES and message.get('raw_answer'):
                with st.expander('Original generated draft — review required'):
                    st.markdown(source_markdown(without_student_prompt(message['raw_answer']), workflow))
            show_source_picker(message['source_ids'], f'turn_{i}_source')
    with st.form(prefix+'tutor_question'):
        question = st.text_area('Your question', key=prefix+'tutor_question_text', height=100,
            placeholder='For example: Why does normal form work well for vertical lines?')
        mode = st.selectbox('Teaching mode', list(TEACHING_MODES),
            format_func=TEACHING_MODES.get, key=prefix+'explanation_mode')
        ask = st.form_submit_button('Ask Gemini', type='primary',disabled=bool(cooldown))
    request = None
    if ask:
        if question.strip():
            request = (question.strip(), mode)
        else:
            st.warning('Write a question first.')
    if lecture_state.get('pending_retry'):
        saved_question, saved_mode = lecture_state['pending_retry']
        saved_mode = saved_mode if saved_mode in TEACHING_MODES else 'quick'
        st.caption(f'Question awaiting an answer ({TEACHING_MODES[saved_mode]}): {saved_question}')
        if st.button('Retry asking Gemini', disabled=bool(cooldown)):
            request = (saved_question, saved_mode)
    if request:
        question, mode = request
        try:
            with st.spinner('Reading relevant lecture pages and asking Gemini…'):
                record, retrieval = request_tutor(workflow, question, mode, session)
            log_event(workflow, {'event': 'tutor_attempt', 'session_id': session,
                'mode': mode, 'generation_id': record['id'], 'status': record['status']})
            if record.get('parsed'):
                lecture_state['messages'].append(tutor_message(record, question, mode))
                lecture_state.pop('pending_retry', None)
                lecture_state.pop('last_error', None)
            else:
                lecture_state['last_error'] = tutor_error(record.get('warnings', []))
                lecture_state['pending_retry'] = (question, mode)
            st.rerun()
        except RuntimeError as error:
            lecture_state['pending_retry'] = (question, mode)
            lecture_state['last_error'] = str(error)
            st.rerun()
        except Exception as error:
            lecture_state['pending_retry'] = (question, mode)
            lecture_state['last_error'] = 'The request could not finish. Your saved lecture materials are still available.'
            log_event(workflow, {'event': 'tutor_exception', 'session_id': session,
                                 'error_type': type(error).__name__})
            st.rerun()
    if lecture_state.get('last_error'):
        st.warning(lecture_state['last_error'])
    if not lecture_state['messages']:
        st.info('No live answers in this conversation yet. You can inspect saved examples below while Gemini is busy.')
    with st.expander('Saved tutor examples — no new API call'):
        st.caption('Previously recorded examples, separate from this live conversation.')
        examples = (materials['tutor_examples'] if using_reviewed_edition else
                    read(workflow.root / 'acceptance_checks.json', []))
        if using_reviewed_edition:
            st.caption('Source-reviewed Qwen examples. Live questions still go to Gemini.')
        for example in examples:
            st.markdown('**' + example['case'] + '**')
            st.markdown(source_markdown(without_student_prompt(example.get('answer') or '') or
                                        'No saved explanation for this example.', workflow))
            show_source_picker(example.get('source_ids', []), 'example_' + example['case'])
    if lecture_state['messages']:
        st.download_button('Download this conversation',
            json.dumps([student_tutor_message(message, explanation_only=True) for message in lecture_state['messages']],
                       indent=2, ensure_ascii=False),
            'smartcampus_conversation.json', 'application/json', key=prefix+'conversation_download')

ledger = read(workflow.root / 'chat_request_ledger.json', {'attempts': 0, 'reserved_tokens': 0})
remaining = max(0, workflow.config.get('chat_max_requests', 20) - ledger['attempts'])
budget_display.metric('Local tutor allowance left', remaining)

if classroom_student:
    st.stop()

with result_tabs[0]:
    quality=read(workflow.root/'content_quality.json',{})
    if quality or any(materials.get(k, {}).get('teaching_review') for k in ('study_guide', 'lecture_quiz')):
        st.subheader('Source and content checks')
        labels={'pending':'Not complete','passed_automated_review':'Automated checks passed',
                'needs_review':'Review required','assistant_reviewed':'Source corrections applied'}
        guide_status=guide.get('content_review', {}).get('status', quality.get('guide', 'pending'))
        if guide_status != 'assistant_reviewed' and any(c.get('review',{}).get('status')=='needs_review' for c in quality.get('chapter_reviews',[])):
            guide_status='needs_review'
        shown_quiz_status = quiz_review_status or quality.get('quiz', 'pending')
        st.write('Study guide: '+labels.get(guide_status,guide_status)+' · Quiz: '+labels.get(shown_quiz_status,shown_quiz_status))
        st.caption('These checks assess source support, concept explanations, quiz answers and selected calculations. Instructor review remains separate; automated checks do not guarantee correctness or completeness.')
        for chapter in quality.get('chapter_reviews',[]):
            for flag in chapter.get('review',{}).get('flags',[]):
                st.warning(flag.get('concept','Concept')+': '+flag.get('reason','Review the original source.'))
    st.subheader('This lecture’s progress and evaluation')
    coverage = workflow.coverage()
    metrics = read(workflow.root / 'suite_results/latest.json', {})
    scores_saved = metrics.get('scores', [])
    case_count = len({r['sample_id'] for r in scores_saved})
    a, b, c = st.columns(3)
    a.metric('Pages processed', f"{coverage['processed_pages']} / {coverage['total_pages']}")
    b.metric('Development questions', str(case_count))
    c.metric('RAGAS metric values', str(sum(r.get('value') is not None for r in scores_saved)))
    st.caption('Page processing measures coverage. Saved development measurements belong to this lecture and are not an overall accuracy score or a held-out benchmark.')
    if not metrics:
        st.info('No RAGAS evaluation has been recorded for these uploaded study materials. Earlier research scores are kept separately.')
    labels = {'faithfulness': 'Faithfulness', 'context_precision': 'Context precision',
              'context_recall': 'Context recall', 'answer_relevancy': 'Answer relevancy'}
    for scope, scores in metrics.get('summary_by_scope', {}).items():
        st.markdown('**' + ('Assistant source-image transcription' if
            'assistant_source_image_transcription' in scope else 'Original extracted text') + '**')
        rows = [{'Metric': labels.get(name, name), 'Mean': round(value['mean'], 3),
                 'Scored cases': value['n_scored']} for name, value in scores.items()]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    comparison_root = PROJECT / 'run/lecture_comparison_v3'
    manifest = read(comparison_root / 'manifest.json', {})
    comparison_lecture = next((name for name, spec in manifest.get('lectures', {}).items()
                               if spec['sha256'] == workflow.doc['sha256']), None)
    if comparison_lecture:
        comparison_scores = read(comparison_root / 'ragas_scores.json', {})
        values = {row['metric']: row['value'] for row in comparison_scores.get('rows', [])
                  if row['arm'] == 'gemini' and row['lecture'] == comparison_lecture
                  and row.get('value') is not None}
        st.markdown('**Saved Gemini tutor benchmark**')
        st.caption('One saved direct answer for this lecture. The judge used extracted lecture text. '
                   'These results are separate from your conversation, guide and quiz.')
        st.dataframe(pd.DataFrame([
            {'Metric': label, 'Score': f'{values[name]:.3f}' if name in values else 'Pending'}
            for name, label in labels.items()
        ]), hide_index=True, width='stretch')
    with st.expander('Metric definitions and limits'):
        st.markdown('''- **Faithfulness:** support for answer claims in the supplied judge context.
- **Context precision:** how early relevant evidence appears in the selected context.
- **Context recall:** reference-answer claims supported by that context.
- **Answer relevancy:** semantic alignment with the question.

These match the paper's metric families, with documented project settings. They do not measure every page's correctness, quiz quality or learning gains. The source-image transcription track still awaits separate verification. Browsing this report never runs a judge.''')
    with st.expander('Generation details'):
        st.write({'models_used_for_accepted_outputs':workflow.state.get('generation_models_used',[]),
                  'current_model':workflow.state.get('runtime_model',workflow.ns['CFG']['model']) if workflow.config.get('allow_model_fallback',False) else workflow.ns['CFG']['model'],
                  'schema_transport':workflow.ns['CFG'].get('schema_mode','json_schema')})
        st.caption('This edition keeps Gemini 3.5 fixed and records bounded retries. Earlier benchmark outputs remain separate.' if not workflow.config.get('allow_model_fallback',False) else 'Any model fallback is recorded with its output.')
    st.divider()
    st.subheader('How your feedback improves the system')
    st.write('Feedback is saved for review. It does not automatically train the LLM, change prompts, alter retrieval, or increase metric scores. We use reports to identify a specific problem, make a targeted change, and compare it with the saved baseline before adopting it.')
    st.caption('Examples: an incorrect answer prompts a source/reference check; irrelevant pages suggest a retrieval issue; confusing controls suggest a UI change. Quiz scores describe this attempt, not measured learning gains.')
    st.subheader('Feedback on this trial')
    st.caption('Real feedback only. Use an anonymous code. These local trial responses are separate from the earlier content approval and from a formal study.')
    dimensions = {
        'ease_starting_conversation': 'It was easy to start a conversation with the tutor.',
        'response_relevance_accuracy': 'Responses were relevant and appeared accurate.',
        'perceived_resistance_to_hallucination': 'The tutor stayed grounded in the supplied material.',
        'overall_recommendation': 'I would recommend this tutor for studying.'}
    with st.form(prefix+'trial_feedback'):
        code = st.text_input('Anonymous trial code', value='trial_' + st.session_state.trial_id[:8])
        role = st.selectbox('Your role', ['student', 'instructor', 'other'])
        ratings = {name: st.radio(label, ['Not rated', '1', '2', '3', '4', '5'],
            horizontal=True, key=prefix+'rating_' + name) for name, label in dimensions.items()}
        st.caption('1 = strongly disagree · 5 = strongly agree. Leave Not rated if you could not assess it.')
        useful = st.text_area('Most useful features')
        comments = st.text_area('Anything confusing, incorrect or missing?')
        feedback_submitted = st.form_submit_button('Save trial feedback')
    if feedback_submitted:
        try:
            save_feedback(workflow, {'trial_code': code.strip(), 'role': role,
                **{name: '' if v == 'Not rated' else v for name, v in ratings.items()},
                'most_useful_features': useful.strip(), 'comments': comments.strip()})
            st.success('Your feedback was saved locally. Thank you.')
        except ValueError as error:
            st.warning(str(error))
    feedback_file = workflow.root / 'trial_ui/feedback.csv'
    if feedback_file.exists():
        st.download_button('Download local trial feedback', csv_download(feedback_file),
                           'smartcampus_trial_feedback.csv', 'text/csv')
