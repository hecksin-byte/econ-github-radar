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
