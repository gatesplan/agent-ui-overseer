import json
import os
import secrets
from pathlib import Path


# 보관 프로세스(탭들의 CLI 터미널과 헤드리스 CLI 를 서버와 따로 열어 두는 프로세스)와 패널 서버 사이에 오가는 메시지 모양과 연결 정보
# 메시지는 JSON 한 줄. 서버가 보내는 요청에 req 번호를 붙이면 보관 프로세스가 같은 번호로 reply 를 돌려준다
# 연결 정보(포트, 프로세스 번호, 토큰)는 기록 폴더의 파일 하나에 둔다. 기록 폴더마다 보관 프로세스가 하나다
class PtyWire:
    # 규약 판. 서버와 보관 프로세스의 판이 다르면 붙지 않는다. 그때는 보관 프로세스까지 다시 띄운다(restart_server.ps1 -Full)
    VERSION = 2
    INFO_FILE = 'pty_host.json'
    # 다시 붙을 때 돌려받는 최근 출력의 양(글자 수). 서버도 같은 양을 남겨 터미널 창이 새로 붙으면 다시 그린다
    HISTORY_LIMIT = 1_000_000
    # 한 줄 메시지의 최대 길이. 최근 출력을 JSON 으로 감싸도 들어가게 넉넉히
    LINE_LIMIT = 64 * 1024 * 1024

    # 서버 → 보관 프로세스
    HELLO = 'hello'          # {token, version} → reply {sessions: [{id, alive, rows, cols, meta, pid, pipe}], pid}
    SPAWN = 'spawn'          # {id, argv, cwd, env, rows, cols, meta, pipe?} → reply {pid}. 이 연결에 붙인 채로 띄운다
                             # pipe {log, err}: 터미널 대신 입출력 통로로 띄운다(헤드리스 claude -p). 출력은 log 파일에 남고 연결로는 흐르지 않는다
    ATTACH = 'attach'        # {id} → reply {history, rows, cols, meta, pid, pipe}. 그 뒤 출력과 끝남은 이 연결로 흐른다
    INPUT = 'input'          # {id, data}: 터미널은 키 입력 그대로. 통로는 한 줄(req 를 붙이면 넣은 뒤 reply)
    SUBMIT = 'submit'        # {id, text, paste}: 글을 넣고 잠시 뒤 Enter. paste 면 bracketed paste 로 감싼다
    RESIZE = 'resize'        # {id, rows, cols}
    TERMINATE = 'terminate'  # {id}
    META = 'meta'            # {id, meta}: 서버가 맡기는 작은 상태. 다시 붙을 때 돌려받는다
    # 보관 프로세스 → 서버
    REPLY = 'reply'          # {req, ok, error?, ...}
    OUTPUT = 'output'        # {id, data}
    EXIT = 'exit'            # {id}

    @staticmethod
    def encode(message: dict) -> bytes:
        return (json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8')

    # 한 줄을 메시지로. 객체가 아니면 ValueError
    @staticmethod
    def decode(line: bytes) -> dict:
        message = json.loads(line.decode('utf-8'))
        if not isinstance(message, dict):
            raise ValueError('메시지가 객체가 아니다')
        return message

    @staticmethod
    def info_path(data_dir: str | Path) -> Path:
        return Path(data_dir) / PtyWire.INFO_FILE

    # 연결 정보 {port, pid, token, version}. 없거나 깨졌으면 None
    @staticmethod
    def read_info(data_dir: str | Path) -> dict | None:
        try:
            info = json.loads(PtyWire.info_path(data_dir).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        if not isinstance(info, dict) or not isinstance(info.get('port'), int) or not info.get('token'):
            return None
        return info

    # 보관 프로세스가 연 포트를 적는다. 임시 파일에 쓰고 이름을 바꿔 반쯤 쓰인 파일을 읽지 않게 한다
    @staticmethod
    def write_info(data_dir: str | Path, port: int, token: str) -> dict:
        info = {'port': port, 'pid': os.getpid(), 'token': token, 'version': PtyWire.VERSION}
        path = PtyWire.info_path(data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(info), encoding='utf-8')
        tmp.replace(path)
        return info

    @staticmethod
    def new_token() -> str:
        return secrets.token_hex(16)
