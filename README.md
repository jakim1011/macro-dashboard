# 주요 거시지표 대시보드 (GitHub Pages, 자동 갱신)
접속 주소: `https://<GitHub계정>.github.io/<저장소이름>/` → 즐겨찾기/홈화면 추가 후 새로고침하면 최신 값

## 설정 (1회, 약 10분)
1. github.com 가입 → New repository 생성 (이름 예: macro-dashboard, Public)
2. 이 폴더 전체를 저장소에 업로드 (Add file → Upload files. `.github` 폴더 포함 — 숨김폴더라 안 보이면 zip을 풀어 폴더째 끌어다 놓기)
3. Settings → Secrets and variables → Actions → New repository secret 2개 등록
   - `FRED_API_KEY` (fred.stlouisfed.org 무료 발급)
   - `ECOS_API_KEY` (ecos.bok.or.kr 무료 발급)
4. Settings → Pages → Source: Deploy from a branch / Branch: main, Folder: /docs → Save
5. Actions 탭 → update-dashboard → Run workflow → 초록 체크면 성공 (1~2분 후 주소 접속 가능)
   - 실패(빨강) 시 로그의 WARN/ERROR 확인. 한국은행 통계코드 문제일 가능성이 가장 큼

## 이후
- 평일 한국시간 07:30 자동 갱신 (진행 중 분기는 당일 기준 '추정치', 분기 종료 후 첫 실행 때 분기말 값으로 확정)
- 해가 바뀌면(1월 첫 실행) 그 해 1/4~4/4 칸이 한꺼번에 생기고, 각 분기가 시작되면 그 칸부터 값이 채워짐
- 한국 GDP 등 수동 값은 저장소의 `data/overrides.csv`를 웹에서 편집
- 수집 실패 시 이전 값 유지
