# Econ GitHub Radar

경제학 연구자에게 쓸모 있는 GitHub 저장소(데이터 목록, AI 도구 목록, 계량경제학 코드 등)를 매일 찾아 웹페이지로 보여 줍니다.

- **새 저장소**: `config.json`의 검색어로 최근 `lookback_days`일 안에 만들어지고 별이 `min_stars`개 이상인 저장소를 찾습니다.
- **목록에 추가된 항목**: `config.json`의 `watch`에 적은 큐레이션 목록(예: `toddrjones/datasets`, `hanlulong/awesome-ai-for-economists`)의 README를 읽고, 처음 실행한 날(기준선) 이후 새로 생긴 링크를 보여 줍니다.

## 구조

| 파일 | 역할 |
|---|---|
| `radar.py` | 수집 스크립트(표준 라이브러리만 씀) |
| `config.json` | 검색어, 기간, 최소 별 수, 감시 목록 |
| `docs/index.html` | GitHub Pages 웹페이지 |
| `docs/data/*.json` | 수집 결과(Actions가 매일 커밋) |
| `docs/feed.xml` | RSS 피드: https://hecksin-byte.github.io/econ-github-radar/feed.xml |
| `.github/workflows/radar.yml` | 매일 06:17 KST 실행 |

- **추천 목록**: 사용자가 승인한 항목만 모은 목록(`docs/curated.json`). 첫 씨앗은 `antontarasenko/awesome-economics`(CC0 1.0)에서 2026-12-04에 살아 있던 링크 85개다.

## 바꾸는 법

- 관련 없는 저장소를 숨기려면 `config.json`의 `hide`에 `owner/repo`를 한 줄 더합니다. 키워드 검색으로만 잡힌 저장소 가운데 The Economist·magazine이 이름이나 설명에 든 것은 자동으로 숨깁니다.
- 추천 목록에 넣으려면 사이트에서 `추천에 추가`를 누릅니다. 줄이 복사되고 GitHub 편집기가 열리면, 마지막 `]` 바로 앞에 붙여 넣고 `note`에 한 줄 설명을 쓴 뒤 커밋합니다.

- 검색어나 감시 목록을 바꾸려면 `config.json`을 고쳐 커밋합니다. 다음 실행부터 반영됩니다.
- 바로 돌리려면 Actions 탭에서 `daily radar` → `Run workflow`를 누릅니다.
- 로컬 실행: `GITHUB_TOKEN=$(gh auth token) python radar.py`

## 한국어 보강 (`enrich.py`)

수집이 끝나면 `enrich.py`가 `docs/enriched.json`에 항목마다 한국어 제목·설명, 분야(`fields`), 종류(`type`), 목차 묶음(`section`), 관련도(`relevance`)를 적고 `docs/ko.json`을 다시 만듭니다.

- 항목 id: 저장소와 감시 목록은 소문자 `owner/repo`, 목록 안의 GitHub 저장소 링크도 같은 id, 그 밖의 링크는 URL, 추천 목록은 `curated:` + URL입니다.
- `section`은 허브 화면의 목차 묶음 10개 중 하나입니다: `ai` AI·연구 자동화, `data` 데이터·자료 출처, `learn` 강의·교재, `method` 계량·인과추론 도구, `model` 경제모형·계산 도구, `workflow` 논문 작업 환경, `people` 경제학자 코드 저장소, `papers` 논문·워킹페이퍼, `career` 학계 동향, `community` 블로그·커뮤니티·링크. API 결과가 없으면 종류와 분야로 정합니다(`rule_section`).
- `by`는 한국어 글의 출처(`manual`·`llm`·`rule`), `labels_by`는 분야·종류·목차 묶음·관련도의 출처입니다. 영어 원문이 바뀌면(`src_hash`가 달라지면) 항목을 다시 만들고, 새 결과가 없으면 한국어 글을 비워 `rule`로 둡니다. 손으로 단 분류(`labels_by: manual`)는 유지합니다.
- AI 번역을 쓰려면 GitHub 저장소의 Settings > Secrets and variables > Actions에 비밀 값 `ANTHROPIC_API_KEY`를 직접 추가합니다. 없으면 규칙으로 만든 분류만 채우고 번역은 비워 둡니다. API 오류가 나도 워크플로는 실패하지 않습니다.
- 모델은 Actions 변수 `RADAR_MODEL`로 바꿉니다(기본 `claude-opus-5-5`). 한 번에 최대 40개 항목을 처리합니다.
- `python enrich.py --offline`: API를 부르지 않습니다. `python enrich.py --validate`: `enriched.json` 전체를 검사하고, 틀린 항목이나 원문과 어긋난 `src_hash`가 있으면 종료 코드 1을 냅니다.
- `python enrich.py --probe ID`: 항목 하나만 실제 API로 번역해 검사하고 저장하지 않습니다. 결과가 틀리거나 호출이 실패하면 종료 코드 1을 냅니다. Actions 탭의 `enrich probe`로 같은 시험을 돌릴 수 있습니다(비밀 값 사용).
