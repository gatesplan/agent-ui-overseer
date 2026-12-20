from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from ...l0.director_record import DirectorRecord
from ...l1.reaction_stats import ReactionStats

INSTRUCTIONS = (
    '디렉터가 자기 기록을 다루는 도구다. 기록 파일을 직접 열지 않고 이 도구로만 읽고 쓴다. '
    '경험은 작업 지시 하나의 기록(목표, 담당 치프, 결과, 사용자 반응)이다. 작업 지시 하나를 마치면 experience_add 로 남기고, '
    '세션에는 들어 있지 않으니 필요할 때 experience_search 로 찾는다. '
    '사용자 반응은 사용자가 뚜렷하게 좋다거나 싫다고 하지 않았으면 none(눈에 띄는 문제나 장점 없이 잘 된 것)으로 둔다. '
    '그때는 반응이 없다가 나중에 반려하거나 다시 시키면 그 경험을 late 로 고친다. 이때 그 경험에서 얻은 기억이 있으면 함께 다시 본다. '
    '기억은 경험들에서 얻은 사용자 경향이고 세션이 시작할 때 들어간다. 경험을 남길 때마다 기억을 고치지는 않는다. '
    '기억은 정리할 때 배울 것이 있는 것만 memory_add, memory_edit, memory_remove 로 고친다. 쉬는 동안 서버가 정리하라고 알리고, 정리가 끝나면 맥락을 비운다. '
    '사용자의 말투 하나에 반응하지 말고 reactions 로 이 사용자의 평소 반응과 견줘 판단한다. '
    '새 부서가 필요하면 chief_create 로 치프를 조직한다. 치프 설정은 모델과 에포트 옵션뿐이다. '
    '만들 때 그 부서가 맡는 일을 한 줄로 함께 적는다. 맡은 일은 치프 세션에 넣는 역할 지시가 아니라, 일을 어느 치프에게 맡길지 고를 때 읽는 그 부서의 책임이다. '
    '치프 목록은 세션이 시작할 때 들어간다. 맡은 일이 넓어지거나 바뀌면 chief_edit 로 고친다.'
)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
REMOVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)
REACTION_HELP = 'reaction: pos(긍정 반응), neg(부정 반응), none(뚜렷한 반응 없음, 잘 된 것으로 본다), late(나중에 반려하거나 다시 시킴).'
MEMORY_HELP = 'kind: value(추구하는 가치), pos(긍정 반응), neg(부정 반응), late(나중에 반려).'
EFFORT_HELP = 'effort: low, medium, high, xhigh, max 중 하나. 빈 글이면 CLI 기본.'


# 디렉터 세션에게 자기 기록(경험, 기억, 치프 조직)과 사용자 반응 통계를 MCP 도구로 내놓는 서버
# 디렉터 세션에만 붙는다. 다른 패널 세션의 overseer MCP 와 따로 띄운다
class DirectorMcp:
    def __init__(self, record: DirectorRecord, stats: ReactionStats):
        self.record = record
        self.stats = stats
        self.server = MCPServer(name='overseer-director', instructions=INSTRUCTIONS)
        add = self.server.add_tool
        add(self.experience_add, name='experience_add', annotations=WRITE,
            description='작업 지시 하나의 경험을 남긴다. goal: 그 지시의 목표, chief: 담당 치프, result: 결과, reaction_text: 사용자 반응을 짧게. ' + REACTION_HELP)
        add(self.experience_search, name='experience_search', annotations=READ_ONLY,
            description='경험을 최근 것부터 찾는다. query 는 띄어 쓴 낱말마다 목표, 치프, 결과, 반응 글 어디엔가 있어야 한다. chief, reaction 으로 거른다. 한 줄씩 보인다. ' + REACTION_HELP)
        add(self.experience_view, name='experience_view', annotations=READ_ONLY, description='경험 하나(예: E-3)를 자세히 본다.')
        add(self.experience_edit, name='experience_edit', annotations=WRITE,
            description='경험 하나의 준 칸만 고친다. 나중에 반려된 경험은 reaction="late" 와 reaction_text 로 고친다. ' + REACTION_HELP)
        add(self.experience_remove, name='experience_remove', annotations=REMOVE, description='쓸모없어진 경험 하나를 지운다. 번호는 다시 쓰지 않는다.')
        add(self.memory_view, name='memory_view', annotations=READ_ONLY, description='기억(사용자 경향)을 번호와 함께 본다. 고치기 전에 번호를 확인한다.')
        add(self.memory_add, name='memory_add', annotations=WRITE, description='기억 한 줄을 더한다. 규칙이 아니라 사용자 경향을 쓴다. ' + MEMORY_HELP)
        add(self.memory_edit, name='memory_edit', annotations=WRITE, description='기억 한 줄의 준 칸만 고친다. ' + MEMORY_HELP)
        add(self.memory_remove, name='memory_remove', annotations=REMOVE, description='필요 없어진 기억 한 줄을 지운다.')
        add(self.reactions, name='reactions', annotations=READ_ONLY,
            description='사용자 반응의 수와 비율. 경험에 남긴 반응과 패널 카드 처리(승인, 수정, 기각 등). 이 사용자의 평소 반응을 아는 기준으로 쓴다.')
        add(self.chief_create, name='chief_create', annotations=WRITE,
            description='새 부서(치프)를 조직한다. name 은 폴더 이름이 된다(\\ / : * ? " < > | 는 쓸 수 없다). '
                        'duty: 그 부서가 맡는 일 한 줄. 어떻게 하는지가 아니라 무엇을 맡는지 쓴다. model 은 /model 값(opus, sonnet 등). ' + EFFORT_HELP)
        add(self.chief_edit, name='chief_edit', annotations=WRITE,
            description='치프가 맡은 일 한 줄(duty)을 바꾼다. 맡은 일이 넓어지거나 바뀌었을 때 쓴다. 모델, 에포트는 바꾸지 않는다.')
        add(self.chiefs, name='chiefs', annotations=READ_ONLY, description='조직된 치프 목록. 한 줄에 이름 (모델, 에포트): 맡은 일.')

    # 경험 --------------------------------------------------------------------

    def experience_add(self, goal: str, chief: str, result: str, reaction: str = 'none', reaction_text: str = '') -> str:
        try:
            x = self.record.add_experience(goal, chief, result, reaction, reaction_text)
        except ValueError as e:
            return f'실패: {e}'
        return f'남김: {self._line(x)}'

    def experience_search(self, query: str = '', chief: str = '', reaction: str = '', limit: int = 20) -> str:
        found = self.record.experiences(query, chief, reaction, limit)
        return '\n'.join(self._line(x) for x in found) or '찾은 경험이 없다'

    def experience_view(self, id: str) -> str:
        x = self.record.experience(id)
        if x is None:
            return f'실패: 없는 경험이다: {id}'
        r = x['reaction']
        return '\n'.join([f'{x["id"]} ({x["at"]})', f'목표: {x["goal"]}', f'담당 치프: {x["chief"]}', f'결과: {x["result"]}',
                          f'사용자 반응: {DirectorRecord.REACTIONS[r["kind"]]}{" · " + r["text"] if r["text"] else ""}'])

    def experience_edit(self, id: str, goal: str | None = None, chief: str | None = None, result: str | None = None,
                        reaction: str | None = None, reaction_text: str | None = None) -> str:
        try:
            x = self.record.edit_experience(id, goal, chief, result, reaction, reaction_text)
        except ValueError as e:
            return f'실패: {e}'
        return f'고침: {self._line(x)}' if x else f'실패: 없는 경험이다: {id}'

    def experience_remove(self, id: str) -> str:
        x = self.record.remove_experience(id)
        return f'지움: {self._line(x)}' if x else f'실패: 없는 경험이다: {id}'

    # 기억 --------------------------------------------------------------------

    def memory_view(self) -> str:
        return '\n'.join(self._memory_line(m) for m in self.record.memory()) or '기억이 아직 없다'

    def memory_add(self, kind: str, line: str) -> str:
        try:
            return f'더함: {self._memory_line(self.record.add_memory(kind, line))}'
        except ValueError as e:
            return f'실패: {e}'

    def memory_edit(self, id: str, kind: str | None = None, line: str | None = None) -> str:
        try:
            m = self.record.edit_memory(id, kind, line)
        except ValueError as e:
            return f'실패: {e}'
        return f'고침: {self._memory_line(m)}' if m else f'실패: 없는 기억이다: {id}'

    def memory_remove(self, id: str) -> str:
        m = self.record.remove_memory(id)
        return f'지움: {self._memory_line(m)}' if m else f'실패: 없는 기억이다: {id}'

    # 반응 통계와 치프 조직 ---------------------------------------------------

    def reactions(self) -> str:
        return self.stats.text()

    def chief_create(self, name: str, duty: str, model: str, effort: str = '') -> str:
        try:
            c = self.record.add_chief(name, duty, model, effort)
        except ValueError as e:
            return f'실패: {e}'
        return f'만듦: {DirectorRecord.chief_line(c)}'

    def chief_edit(self, name: str, duty: str) -> str:
        try:
            c = self.record.set_chief_duty(name, duty)
        except ValueError as e:
            return f'실패: {e}'
        return f'고침: {DirectorRecord.chief_line(c)}' if c else f'실패: 없는 치프다: {name}'

    def chiefs(self) -> str:
        return '\n'.join(DirectorRecord.chief_line(c) for c in self.record.chiefs()) or '조직된 치프가 아직 없다'

    def run(self) -> None:
        self.server.run()

    # 한 줄 꼴 -----------------------------------------------------------------

    @staticmethod
    def _line(x: dict) -> str:
        r = x['reaction']
        return f'{x["id"]} [{DirectorRecord.REACTIONS[r["kind"]]}] {x["goal"]} · {x["chief"]} · {x["result"]}{" · 반응: " + r["text"] if r["text"] else ""}'

    @staticmethod
    def _memory_line(m: dict) -> str:
        return f'{m["id"]} [{DirectorRecord.MEMORY_KINDS[m["kind"]]}] {m["line"]}'
