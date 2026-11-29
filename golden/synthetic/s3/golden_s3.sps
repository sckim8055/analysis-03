* Encoding: UTF-8.
*======================================================================.
* 합성 골든 세트 S3 — 부트스트랩 추정값 저장 시험 (syn_a.sav)
* S1 을 실행한 뒤에 실행하세요. 1분 안에 끝납니다.
*
* 실행하면 새 데이터 창이 하나 열릴 수 있습니다.
*  - 열리면: 그 창에서 파일 > 다른 이름으로 저장 > boot_m4.sav 로 저장해 보내 주세요.
*  - 안 열리거나 오류가 나면: 결과 뷰어만 .spv 로 저장해 보내 주세요.
*======================================================================.

* 아래 경로를 syn_a.sav 와 process.sps 가 들어 있는 폴더로 바꾸세요.
CD 'C:\golden'.
GET FILE='syn_a.sav'.
DATASET NAME syna3 WINDOW=FRONT.
INSERT FILE='process.sps'.
COMPUTE xa  = MEAN(xa1, xa2, 8 - xa3, xa4).
COMPUTE med = MEAN(m1, m2, m3, 8 - m4, m5).
COMPUTE yv  = MEAN(y1, y2, y3, y4, y5).
EXECUTE.
process y=yv /x=xa /m=med /model=4 /boot=5000 /seed=20261129 /save=1.
