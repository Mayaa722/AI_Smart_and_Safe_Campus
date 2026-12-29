"""A concise overview, separate from the comprehensive study guide.

Every page must have been processed first. This synthesis uses labelled model
notes, not a second independent reading of all source images.
"""
import json
import re
from lecture_workflow import obj, STR, STRINGS, fingerprint, all_citations, write
from material_completion import validate_material_body

VERSION = 'lecture_summary_v2'
SCHEMA = obj({'title':STR, 'body':STR, 'citations':STRINGS, 'uncertainties':STRINGS})
SUMMARY_PARTS = ('opening', 'middle', 'closing')
GROQ_BRIEF_SCHEMA = obj({'title':STR, **dict.fromkeys(SUMMARY_PARTS, STR),
                         'citations':STRINGS, 'uncertainties':STRINGS})

def validate_groq_summary_end(body):
    validate_material_body(body)
    tail = re.sub(r'\[[0-9a-f]{12}:p\d+\]', '', body).rstrip()
    if not re.search(r'[.!?][\)\]"”’*]*$', tail):
        raise ValueError('Output rejected: finish the summary with a complete prose sentence.')

def assemble_groq_summary(data, bands):
    paragraphs = []
    for name, band in zip(SUMMARY_PARTS, bands):
        paragraph = data[name].strip()
        validate_groq_summary_end(paragraph)
        inline = set(re.findall(r'\[([0-9a-f]{12}:p\d+)\]', paragraph))
        if not inline or not inline <= set(band):
            raise ValueError(f'Summary {name} needs an inline citation from that part of the lecture.')
        paragraphs.append(paragraph)
    return '\n\n'.join(paragraphs)


def build_summary(w):
    if not w.coverage()['processing_complete']:
        raise ValueError('Read every lecture page before creating the lecture summary.')
    sections=[s['record']['parsed'] for s in sorted(w.state['sections'],key=lambda s:s['index']) if s['status']=='accepted']
    identity=fingerprint({'version':VERSION,'source':w.doc['sha256'],'model':w.ns['CFG']['model'],'sections':sections})
    previous=w.state['artifacts'].get('lecture_summary',{})
    # Compact section concepts bound synthesis size without clipping the end of
    # a long lecture. Each accepted source batch contributes equally.
    context='MODEL-DERIVED SOURCE NOTES, NOT INDEPENDENT VERIFICATION:\n'+json.dumps([
        {'title':s['title'],'pages':[{'source_id':p['source_id'],'summary':p['summary'],
          'kind':p['kind'],'uncertainties':p['uncertainties']} for p in s['pages']]} for s in sections],ensure_ascii=False)
    allowed={p['source_id'] for p in w.doc['pages']}
    content_ids=[p['source_id'] for s in sections for p in s['pages'] if p['kind']=='content']
    groq=w.config.get('provider')=='groq'
    bands=[content_ids[i*len(content_ids)//3:(i+1)*len(content_ids)//3] for i in range(3)] if groq and len(content_ids)>=9 else []
    brief = bool(bands and w.config.get('groq_performance_v1'))
    def validate(data):
        if brief and 'body' not in data:
            data = {**data, 'body':assemble_groq_summary(data, bands)}
        if not data['body'].strip() or not data['citations'] or set(all_citations(data))-allowed:
            raise ValueError('Summary needs a body and valid source citations.')
        if len(data['body'].split())>850:
            raise ValueError('Summary exceeds 850 words; shorten without dropping major topics.')
        if groq:
            validate_groq_summary_end(data['body'])
        else:
            validate_material_body(data['body'])
        inline=set(re.findall(r'\[([0-9a-f]{12}:p\d+)\]', data['body']))
        if inline - allowed:
            raise ValueError('The summary cites a page outside the lecture.')
        if any(not inline.intersection(band) for band in bands):
            raise ValueError('Output rejected: summary needs inline citations from early, middle and late content pages.')
    if previous.get('parsed') and previous.get('summary_identity')==identity:
        if not groq:
            return True
        try:
            validate(previous['parsed'])
        except ValueError:
            pass
        else:
            return True
    length = '150–200 words' if groq else '350-650 words (hard maximum 850)'
    ending = ' End with a complete prose sentence.' if groq else ''
    instruction = (
        f'Write a SHORT lecture overview of {length}, distinct from the detailed study guide. '
        'Cover the beginning, middle AND end; group related concepts under clear headings. Include the main definitions, '
        'relationships, essential formulas with domain restrictions, and a compact comparison table only if useful. '
        'Explain the takeaway of important diagrams rather than inventing their geometry. Cite exact source IDs in the body. '
        'Preserve source uncertainty and distinguish a source claim from additional teaching. No new worked exercises or quiz. '
        'The overview is for quick revision; the full guide remains the detailed resource. Body is student-facing Markdown. '
        'Use a small set of genuinely supporting citations (typically 8-15), not a list of every page. '
        'These are compact page summaries: do not reconstruct an absent formula or detail by guessing. '
        f'Use plain ASCII equations for the existing math renderer.{ending}')
    if brief:
        instruction = (
            'Write a short whole-lecture revision summary in three separate prose fields. '
            'Use opening, middle, and closing for the matching thirds of substantive material. '
            'Each paragraph has two or three complete sentences, about 35–55 words, and one or two '
            'exact [source_id] citations from its own third. Use one bracket for each source ID. '
            'Finish every paragraph with sentence punctuation. Cover the major topic or distinction of '
            'each third. List the inline citation IDs and only relevant uncertainties. No tables or exercises.'
        )
    record=w.request('lecture_summary',w.doc['pages'],instruction,
        schema=GROQ_BRIEF_SCHEMA if brief else SCHEMA,context=context,images=False,validator=validate)
    if brief and record.get('parsed'):
        record = {**record, 'parsed':{**record['parsed'],
                  'body':assemble_groq_summary(record['parsed'], bands)}}
        record['assembly_policy'] = 'groq_three_evidenced_paragraphs_v1'
    record['summary_identity']=identity
    record['summary_version']=VERSION
    record['evidence_policy']='Synthesis of all accepted visual page notes; not independent source verification or instructor approval.'
    if previous and previous.get('output_hash')!=record.get('output_hash'):
        w.state.setdefault('superseded_artifacts',[]).append({'artifact':'lecture_summary','record':previous})
    w.state['artifacts']['lecture_summary']=record
    w.save()
    if record.get('parsed'):
        (w.root/'LECTURE_SUMMARY.md').write_text('# '+record['parsed']['title']+'\n\n'+record['parsed']['body']+'\n\n'+
            '\n'.join('Uncertainty: '+u for u in record['parsed']['uncertainties']),encoding='utf-8')
        return True
    return False
