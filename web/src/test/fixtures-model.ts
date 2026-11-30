// 6·7단계 고정 응답 (scripts/record-fixtures-model.mjs 가 실제 로컬 서버에서 합성 자료로 기록).
import type { DocPutResult, StoredDoc } from '../api/types-analysis';
import type { HypothesesResponse, MatchResponse, TemplateCatalog } from '../api/types-model';
import type { CategoryList, Workspace } from '../api/types-workspace';
import type { components } from '../api/schema';

type VerdictsDocPutResult = components['schemas']['VerdictsDocPutResult'];
import categoriesSample from './fixtures/step67_categories_sample.json';
import docHypotheses from './fixtures/step67_doc_hypotheses.json';
import docHypothesesMissing from './fixtures/step67_doc_hypotheses_missing.json';
import docMapping from './fixtures/step67_doc_mapping.json';
import docMappingColumns from './fixtures/step67_doc_mapping_columns.json';
import matchM7Column from './fixtures/step67_match_m7_column.json';
import docModel from './fixtures/step67_doc_model.json';
import docModelMissing from './fixtures/step67_doc_model_missing.json';
import hypothesesM59Merged from './fixtures/step67_hypotheses_m59_merged.json';
import hypothesesM7 from './fixtures/step67_hypotheses_m7.json';
import hypothesesM7Merged from './fixtures/step67_hypotheses_m7_merged.json';
import hypothesesMultiX from './fixtures/step67_hypotheses_multi_x.json';
import putModelMultiX from './fixtures/step67_put_model_multi_x.json';
import hypothesesM7Reordered from './fixtures/step67_hypotheses_m7_reordered.json';
import hypothesesNoMatch from './fixtures/step67_hypotheses_no_match.json';
import matchError from './fixtures/step67_match_error.json';
import matchM14 from './fixtures/step67_match_m14.json';
import matchM4 from './fixtures/step67_match_m4.json';
import matchM59 from './fixtures/step67_match_m59.json';
import matchM6 from './fixtures/step67_match_m6.json';
import matchM7 from './fixtures/step67_match_m7.json';
import matchMalformed from './fixtures/step67_match_malformed.json';
import matchMultiX from './fixtures/step67_match_multi_x.json';
import matchNoMatch from './fixtures/step67_match_no_match.json';
import matchRegression from './fixtures/step67_match_regression.json';
import planGet from './fixtures/step67_plan_get.json';
import planMissing from './fixtures/step67_plan_missing.json';
import planSubFactor from './fixtures/step67_plan_sub_factor.json';
import putHypotheses from './fixtures/step67_put_hypotheses.json';
import putHypothesesInvalid from './fixtures/step67_put_hypotheses_invalid.json';
import putHypothesesReordered from './fixtures/step67_put_hypotheses_reordered.json';
import putModelInvalid from './fixtures/step67_put_model_invalid.json';
import putModelM14 from './fixtures/step67_put_model_m14.json';
import putModelM4 from './fixtures/step67_put_model_m4.json';
import putModelM59 from './fixtures/step67_put_model_m59.json';
import putModelM6 from './fixtures/step67_put_model_m6.json';
import putModelM7 from './fixtures/step67_put_model_m7.json';
import templates from './fixtures/step67_templates.json';
import workspace from './fixtures/step67_workspace.json';
import criterionInvalid from './fixtures/step67_criterion_invalid.json';
import criterionPut from './fixtures/step67_criterion_put.json';
import criterionRestore from './fixtures/step67_criterion_restore.json';
import docVerdicts from './fixtures/step67_doc_verdicts.json';
import docVerdictsMissing from './fixtures/step67_doc_verdicts_missing.json';
import docMappingTwoY from './fixtures/step67_doc_mapping_two_y.json';
import hypothesesTwoY from './fixtures/step67_hypotheses_two_y.json';
import matchTwoY from './fixtures/step67_match_two_y.json';
import putModelTwoY from './fixtures/step67_put_model_two_y.json';
import type { Recorded } from './fixtures';

type ErrorBody = { error: { code: string; message: string; detail: unknown } };

const r = <T>(x: unknown) => x as Recorded<T>;

export const fx67 = {
  categoriesSample: r<CategoryList>(categoriesSample),
  docHypotheses: r<StoredDoc>(docHypotheses),
  docHypothesesMissing: r<ErrorBody>(docHypothesesMissing),
  docMapping: r<DocPutResult>(docMapping),
  docMappingColumns: r<DocPutResult>(docMappingColumns),
  matchM7Column: r<MatchResponse>(matchM7Column),
  docModel: r<StoredDoc>(docModel),
  docModelMissing: r<ErrorBody>(docModelMissing),
  hypothesesM59Merged: r<HypothesesResponse>(hypothesesM59Merged),
  hypothesesM7: r<HypothesesResponse>(hypothesesM7),
  hypothesesM7Merged: r<HypothesesResponse>(hypothesesM7Merged),
  hypothesesMultiX: r<HypothesesResponse>(hypothesesMultiX),
  putModelMultiX: r<DocPutResult>(putModelMultiX),
  hypothesesM7Reordered: r<HypothesesResponse>(hypothesesM7Reordered),
  hypothesesNoMatch: r<HypothesesResponse>(hypothesesNoMatch),
  matchError: r<MatchResponse>(matchError),
  matchM14: r<MatchResponse>(matchM14),
  matchM4: r<MatchResponse>(matchM4),
  matchM59: r<MatchResponse>(matchM59),
  matchM6: r<MatchResponse>(matchM6),
  matchM7: r<MatchResponse>(matchM7),
  matchMalformed: r<ErrorBody>(matchMalformed),
  matchMultiX: r<MatchResponse>(matchMultiX),
  matchNoMatch: r<MatchResponse>(matchNoMatch),
  matchRegression: r<MatchResponse>(matchRegression),
  planGet: r<StoredDoc>(planGet),
  planMissing: r<ErrorBody>(planMissing),
  planSubFactor: r<DocPutResult>(planSubFactor),
  putHypotheses: r<DocPutResult>(putHypotheses),
  putHypothesesInvalid: r<ErrorBody>(putHypothesesInvalid),
  putHypothesesReordered: r<DocPutResult>(putHypothesesReordered),
  putModelInvalid: r<ErrorBody>(putModelInvalid),
  putModelM14: r<DocPutResult>(putModelM14),
  putModelM4: r<DocPutResult>(putModelM4),
  putModelM59: r<DocPutResult>(putModelM59),
  putModelM6: r<DocPutResult>(putModelM6),
  putModelM7: r<DocPutResult>(putModelM7),
  templates: r<TemplateCatalog>(templates),
  workspace: r<Workspace>(workspace),
  // 가설별 판정 기준 (verdicts 문서; T-41 POST hypotheses/{id}/criterion)
  criterionPut: r<VerdictsDocPutResult>(criterionPut),
  criterionInvalid: r<ErrorBody>(criterionInvalid),
  criterionRestore: r<VerdictsDocPutResult>(criterionRestore),
  docVerdicts: r<StoredDoc>(docVerdicts),
  docVerdictsMissing: r<ErrorBody>(docVerdictsMissing),
  // Y 둘 (매핑에 둘째 종속변수 yv2)
  docMappingTwoY: r<DocPutResult>(docMappingTwoY),
  matchTwoY: r<MatchResponse>(matchTwoY),
  putModelTwoY: r<DocPutResult>(putModelTwoY),
  hypothesesTwoY: r<HypothesesResponse>(hypothesesTwoY),
};
