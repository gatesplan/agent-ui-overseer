# 테스트용 가짜 claude -p (stream-json). 받은 글을 되돌려 쓰고 턴 끝(result)을 남긴다
# 글에 CRASH 가 있으면 FAKE_DIR 에 표식이 없을 때 한 번만 턴 중간에 죽는다. SLOW 가 있으면 1.5초 뒤 답한다
import json
import os
import sys
import time

sys.stdin.reconfigure(encoding='utf-8')
sys.stdout.reconfigure(encoding='utf-8')
args = sys.argv[1:]
sid = args[args.index('--resume') + 1] if '--resume' in args else args[args.index('--session-id') + 1]


def out(row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


out({'type': 'system', 'subtype': 'init', 'session_id': sid, 'model': 'fake', 'argv': args, 'cwd': os.getcwd()})
while True:
    raw = sys.stdin.readline()
    if not raw:
        break
    if not raw.strip():
        continue
    msg = json.loads(raw)
    text = msg['message']['content']
    out({'type': 'user', 'isReplay': True, 'message': msg['message'], 'session_id': sid})
    flag = os.path.join(os.environ.get('FAKE_DIR', '.'), 'crashed')
    if 'CRASH' in text and not os.path.exists(flag):
        open(flag, 'w').close()
        os._exit(3)
    if 'SLOW' in text:
        time.sleep(1.5)
    out({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'ok'}]}})
    out({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': '답: ' + text.splitlines()[-1], 'session_id': sid})
