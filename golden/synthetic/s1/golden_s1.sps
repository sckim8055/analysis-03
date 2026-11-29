* Encoding: UTF-8.
*======================================================================.
* 합성 골든 세트 S1 — syn_a.sav (가짜 응답 320명, 7점 척도, 역문항 2개)
* 기준 환경: SPSS 22 + PROCESS 4.3.1
*
* 실행 방법
*  1) syn_a.sav 와 이 파일을 process.sps 가 있는 기존 검증 폴더에 넣습니다.
*  2) 전체 선택(Ctrl+A) 후 실행(Ctrl+R). 부트스트랩 때문에 몇 분 걸립니다.
*  3) 결과 뷰어를 .spv 로 저장해서 보내 주세요.
*  4) 중간에 빨간 오류가 나와도 멈추지 말고 끝까지 실행해 주세요
*     (일부 명령은 PROCESS 가 거부하는지 보려고 일부러 넣었습니다).
*======================================================================.

* 아래 경로를 syn_a.sav 와 process.sps 가 들어 있는 폴더로 바꾸세요.
CD 'C:\golden'.
GET FILE='syn_a.sav'.
DATASET NAME syna WINDOW=FRONT.
SPLIT FILE OFF.
FILTER OFF.
USE ALL.
WEIGHT OFF.
SHOW VERSION LOCALE UNICODE.
INSERT FILE='process.sps'.

* 역문항 뒤집기(8 - 원값) 후 점수 계산.
COMPUTE xa3r = 8 - xa3.
COMPUTE m4r  = 8 - m4.
COMPUTE xa  = MEAN(xa1, xa2, xa3r, xa4).
COMPUTE xb  = MEAN(xb1, xb2, xb3, xb4).
COMPUTE xc  = MEAN(xc1, xc2, xc3).
COMPUTE med = MEAN(m1, m2, m3, m4r, m5).
COMPUTE wv  = MEAN(w1, w2, w3, w4).
COMPUTE yv  = MEAN(y1, y2, y3, y4, y5).
COMPUTE xall = MEAN(xa1, xa2, xa3r, xa4, xb1, xb2, xb3, xb4, xc1, xc2, xc3).
EXECUTE.

*----------------------------------------------------------------------.
* A. 요인분석 (부호·열 순서·종료 규칙 추가 확인)
*----------------------------------------------------------------------.
* A1. 전체 문항 묶음, 고유값 1 기준 (역문항 뒤집은 값).
FACTOR /VARIABLES xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3 m1 m2 m3 m4r m5 w1 w2 w3 w4 y1 y2 y3 y4 y5
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA MINEIGEN(1) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

* A2. 독립변수 문항만, 고유값 1 기준.
FACTOR /VARIABLES xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA MINEIGEN(1) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

* A3. 독립변수 문항, 역문항을 뒤집지 않은 원값 (음수 적재값 부호 확인).
FACTOR /VARIABLES xa1 xa2 xa3 xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA MINEIGEN(1) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

* A4. 독립변수 문항, 요인 2개 고정.
FACTOR /VARIABLES xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA FACTORS(2) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

* A5. 독립변수 문항, 요인 4개 고정.
FACTOR /VARIABLES xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA FACTORS(4) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

* A6. 전체 문항, 고유값 기준 0.5 (요인 수 많은 경우).
FACTOR /VARIABLES xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3 m1 m2 m3 m4r m5 w1 w2 w3 w4 y1 y2 y3 y4 y5
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA MINEIGEN(0.5) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

* A7. 매개변수 문항만 (요인 1개, 회전 불가 메시지 확인).
FACTOR /VARIABLES m1 m2 m3 m4r m5
  /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION
  /FORMAT SORT /CRITERIA MINEIGEN(1) ITERATE(25) /EXTRACTION PC
  /CRITERIA ITERATE(25) /ROTATION VARIMAX /METHOD=CORRELATION.

*----------------------------------------------------------------------.
* B. 신뢰도 (역문항 뒤집기 전/후)
*----------------------------------------------------------------------.
RELIABILITY /VARIABLES=xa1 xa2 xa3r xa4 /SCALE('xa') ALL /MODEL=ALPHA /SUMMARY=TOTAL.
RELIABILITY /VARIABLES=xa1 xa2 xa3 xa4  /SCALE('xa_raw') ALL /MODEL=ALPHA /SUMMARY=TOTAL.
RELIABILITY /VARIABLES=xc1 xc2 xc3 /SCALE('xc') ALL /MODEL=ALPHA /SUMMARY=TOTAL.
RELIABILITY /VARIABLES=m1 m2 m3 m4r m5 /SCALE('med') ALL /MODEL=ALPHA /SUMMARY=TOTAL.

*----------------------------------------------------------------------.
* C. 빈도·기술통계·상관·정규성
*----------------------------------------------------------------------.
FREQUENCIES VARIABLES=gender agegrp region xa1.
DESCRIPTIVES VARIABLES=xa xb xc med wv yv /STATISTICS=MEAN STDDEV MIN MAX SKEWNESS KURTOSIS.
CORRELATIONS /VARIABLES=xa xb xc med wv yv /PRINT=TWOTAIL NOSIG /MISSING=PAIRWISE.
EXAMINE VARIABLES=nrm1 nrm2 nrm3 xa /PLOT NPPLOT /STATISTICS DESCRIPTIVES /MISSING LISTWISE /NOTOTAL.
EXAMINE VARIABLES=nrm1 nrm2 BY region /PLOT NPPLOT /STATISTICS DESCRIPTIVES /MISSING LISTWISE /NOTOTAL.

*----------------------------------------------------------------------.
* D. t검정·분산분석 (작은 집단 20명·12명 포함)
*----------------------------------------------------------------------.
T-TEST GROUPS=gender(1 2) /VARIABLES=xa med yv /CRITERIA=CI(.95).
ONEWAY xa med yv BY region /STATISTICS DESCRIPTIVES HOMOGENEITY WELCH /POSTHOC=SCHEFFE GH ALPHA(0.05).
ONEWAY xa med yv BY agegrp /STATISTICS DESCRIPTIVES HOMOGENEITY WELCH /POSTHOC=SCHEFFE GH ALPHA(0.05).
CROSSTABS /TABLES=gender BY region agegrp /STATISTICS=CHISQ PHI /CELLS=COUNT EXPECTED ROW.

*----------------------------------------------------------------------.
* E. 회귀 (공차·VIF·Durbin-Watson 포함)
*----------------------------------------------------------------------.
REGRESSION /MISSING LISTWISE /STATISTICS COEFF OUTS R ANOVA COLLIN TOL CHANGE
  /DEPENDENT yv /METHOD=ENTER xa xb xc /METHOD=ENTER med /RESIDUALS DURBIN.

* 조절 위계적 회귀 (평균중심화).
COMPUTE one = 1.
AGGREGATE /OUTFILE=* MODE=ADDVARIABLES /BREAK=one
  /mxa=MEAN(xa) /mwv=MEAN(wv) /mmed=MEAN(med).
COMPUTE cxa = xa - mxa.
COMPUTE cwv = wv - mwv.
COMPUTE cmed = med - mmed.
COMPUTE cmedwv = cmed * cwv.
COMPUTE gdum = gender - 1.
COMPUTE cxag = cxa * gdum.
EXECUTE.
REGRESSION /MISSING LISTWISE /STATISTICS COEFF OUTS R ANOVA COLLIN TOL CHANGE
  /DEPENDENT yv /METHOD=ENTER cmed /METHOD=ENTER cwv /METHOD=ENTER cmedwv.
REGRESSION /MISSING LISTWISE /STATISTICS COEFF OUTS R ANOVA CHANGE
  /DEPENDENT med /METHOD=ENTER cxa /METHOD=ENTER gdum /METHOD=ENTER cxag.

*----------------------------------------------------------------------.
* P. PROCESS — 지금까지 확인하지 못한 조합
*----------------------------------------------------------------------.
* P01 모델 4 + 공변량 + 표준화 계수.
process y=yv /x=xa /m=med /cov=xb xc /model=4 /total=1 /normal=1 /stand=1 /boot=5000 /seed=20261129.
* P02 모델 6 + 공변량.
process y=yv /x=xa /m=med wv /cov=xb xc /model=6 /total=1 /boot=5000 /seed=20261129.
* P03 모델 1 + 공변량, 중심화 없음.
process y=yv /x=med /w=wv /cov=xa xb /model=1 /moments=1 /jn=1.
* P04 모델 1 조건값 기본(16·50·84 백분위수) + J-N.
process y=yv /x=med /w=wv /model=1 /center=1 /jn=1.
* P05 모델 1 연속형 W, center=2.
process y=yv /x=med /w=wv /model=1 /center=2 /moments=1.
* P06 모델 1 집단 W, center=2.
process y=med /x=xa /w=gender /model=1 /center=2.
* P07 모델 7 + 공변량 (연속형 W).
process y=yv /x=xa /m=med /w=wv /cov=xb xc /model=7 /center=1 /moments=1 /boot=5000 /seed=20261129.
* P08 모델 7 조건값 기본(백분위수).
process y=yv /x=xa /m=med /w=wv /model=7 /center=1 /boot=5000 /seed=20261129.
* P09 모델 14 + 공변량 (연속형 W).
process y=yv /x=xa /m=med /w=wv /cov=xb xc /model=14 /center=1 /moments=1 /boot=5000 /seed=20261129.
* P10 모델 8 집단 W.
process y=yv /x=xa /m=med /w=gender /model=8 /boot=5000 /seed=20261129.
* P11 모델 14 집단 W.
process y=yv /x=xa /m=med /w=gender /model=14 /boot=5000 /seed=20261129.
* P12 모델 15 집단 W.
process y=yv /x=xa /m=med /w=gender /model=15 /boot=5000 /seed=20261129.
* P13 모델 58 집단 W.
process y=yv /x=xa /m=med /w=gender /model=58 /boot=5000 /seed=20261129.
* P14 모델 59 집단 W + 공변량.
process y=yv /x=xa /m=med /w=gender /cov=xb xc /model=59 /boot=5000 /seed=20261129.
* P15 모델 5 집단 W.
process y=yv /x=xa /m=med /w=gender /model=5 /boot=5000 /seed=20261129.
* P16 모델 83 집단 W.
process y=yv /x=xa /m=med wv /w=gender /model=83 /boot=5000 /seed=20261129.
* P17 모델 85 집단 W.
process y=yv /x=xa /m=med wv /w=gender /model=85 /boot=5000 /seed=20261129.
* P18 모델 92 집단 W.
process y=yv /x=xa /m=med wv /w=gender /model=92 /boot=5000 /seed=20261129.
* P19 모델 8 다범주 W.
process y=yv /x=xa /m=med /w=agegrp /mcw=1 /model=8 /boot=5000 /seed=20261129.
* P20 모델 14 다범주 W.
process y=yv /x=xa /m=med /w=agegrp /mcw=1 /model=14 /boot=5000 /seed=20261129.
* P21 모델 3 (W 집단, Z 연속형).
process y=yv /x=med /w=gender /z=wv /model=3 /center=2 /moments=1.
* P22 모델 2 + 공변량.
process y=yv /x=med /w=wv /z=gender /cov=xa /model=2 /center=2 /moments=1.
* P23 모델 4 신뢰수준 90%.
process y=yv /x=xa /m=med /model=4 /conf=90 /boot=5000 /seed=20261129.
* P24 모델 4 부트스트랩 끄기 시도 (거부되면 오류 그대로 두세요).
process y=yv /x=xa /m=med /model=4 /boot=0 /normal=1 /total=1.

* P25 집단별 실행 (성별 1만 골라 같은 분석).
DATASET COPY synag1.
DATASET ACTIVATE synag1.
SELECT IF (gender = 1).
EXECUTE.
process y=yv /x=xa /m=med /w=wv /model=7 /center=1 /moments=1 /boot=5000 /seed=20261129.
process y=yv /x=med /w=wv /model=1 /center=1 /moments=1.
DATASET ACTIVATE syna.
DATASET CLOSE synag1.
