import pathlib
def paras(n):
    return pathlib.Path(f'prompts/{n}.txt').read_text(encoding='utf-8').replace('\r\n','\n').strip().split('\n\n')
v1, v2 = paras('v1'), paras('v2')
assert len(v1)==15 and len(v2)==8
parts = {
 'agent_shared':  [v1[i] for i in (0,1,8,9,10,12,14)] + v2[0:2],
 'agent_support': [v1[i] for i in (2,3,5,6,7,11)] + ['You may offer a study plan once.'],
 'agent_planning':[v1[i] for i in (4,13)] + v2[2:8] + ['If the student sounds upset, acknowledge it first, then ask if they want to plan now.'],
}
used = [p for v in parts.values() for p in v]
assert all(used.count(p)==1 for p in v1+v2)
for name, p in parts.items():
    pathlib.Path(f'prompts/{name}.txt').write_text('\n\n'.join(p)+'\n', encoding='utf-8')
    print(name, len('\n\n'.join(p)))
print('v1+v2', len('\n\n'.join(v1+v2)))

def edit(path, pairs):
    s = open(path,'rb').read().decode('utf-8'); nl = '\r\n' if '\r\n' in s else '\n'
    for old, new in pairs:
        old, new = old.replace('\n',nl), new.replace('\n',nl)
        assert s.count(old)==1, (path, old)
        s = s.replace(old, new)
    open(path,'wb').write(s.encode('utf-8'))

edit('server.py', [
 ('from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError\n',
  'from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError\nfrom orchestrator import AGENT_PROMPTS, route\n'),
 ('    client_now: Optional[str] = None\n\n\nclass ChatResponse',
  '    client_now: Optional[str] = None\n    last_agent: str = ""  # agent that wrote the last reply (V2)\n\n\nclass ChatResponse'),
 ('    blocked_fields: List[str] = []\n\n\nclass ScheduleParseRequest',
  '    blocked_fields: List[str] = []\n    agent: Optional[str] = None  # "support" or "planning" (V2 only)\n\n\nclass ScheduleParseRequest'),
 ('        system_prompt = "\\n\\n".join(read_prompt(name) for name in PROMPT_FILES[req.version])\n',
  '        # orchestrator: only V2 uses agents; V0 and V1 stay as they were\n        agent = None\n        prompt_names = PROMPT_FILES[req.version]\n        if is_v2:\n            agent, rule = route(client, student_message, history, req.last_agent)\n            prompt_names = AGENT_PROMPTS[agent]\n            if DEBUG_PROFILE_INJECTION:\n                print(f"[DEBUG] Route: agent={agent} rule={rule}")\n        system_prompt = "\\n\\n".join(read_prompt(name) for name in prompt_names)\n'),
 ('            blocked_fields=blocked_fields,\n        )\n\n    except (OSError, CloudflareError)',
  '            blocked_fields=blocked_fields,\n            agent=agent,\n        )\n\n    except (OSError, CloudflareError)'),
])

edit('static/index.html', [
 ('      chat.messages = []; chat.history = []; chat.summary = {};', '      chat.messages = []; chat.history = []; chat.summary = {}; chat.lastAgent = "";'),
 ('chat.messages.forEach(m => appendBubble(m.role, m.content, m.isError));', 'chat.messages.forEach(m => appendBubble(m.role, m.content, m.isError, false, m.agent));'),
 ('    function appendBubble(role, text, isError = false, isTyping = false) {', '    const AGENT_LABELS = { support: "Support", planning: "Planning" };\n\n    function appendBubble(role, text, isError = false, isTyping = false, agent = "") {'),
 ('            <div class="bubble">${innerHtml}</div>\n', '            <div class="bubble">${innerHtml}</div>\n            ${AGENT_LABELS[agent] ? `<div class="agent-label" style="font-size:11px;color:var(--text-secondary);margin-top:4px">${AGENT_LABELS[agent]}</div>` : ""}\n'),
 ('          summary: chat.summary,\n          use_summary', '          summary: chat.summary,\n          last_agent: chat.lastAgent || "",\n          use_summary'),
 ('        chat.messages.push({ role: "assistant", content: data.reply });\n', '        chat.messages.push({ role: "assistant", content: data.reply, agent: data.agent || "" });\n        if (data.agent) chat.lastAgent = data.agent;\n'),
 ('        appendBubble("assistant", data.reply);\n', '        appendBubble("assistant", data.reply, false, false, data.agent);\n'),
])
