// F10 (계정 모드) 시험의 고정 응답: scripts/record-fixtures-accounts.mjs 가 계정 모드 로컬 서버(메일 = 로그)에서 기록한 것.
// 이메일은 모두 *@example.org, 링크 토큰·코드·쿠키는 들어 있지 않다 (기록 스크립트와 repo-rules 시험이 확인).
// config_legacy_* 는 launch·local 방식 서버의 GET /auth/config 응답 (토큰 없는 요청 → 401).
import type { Recorded } from './fixtures';
import adminAudit from './fixtures/f10_admin_audit.json';
import adminInvites from './fixtures/f10_admin_invites.json'; // T-54
import configMailOut from './fixtures/f10_config_mail_out.json'; // T-54
import configInvite from './fixtures/f10_config_invite.json'; // T-54
import signupInviteRequired from './fixtures/f10_signup_invite_required.json'; // T-54
import verifyEmailRequired from './fixtures/f10_verify_email_required.json'; // T-54
import verifyEmailMismatch from './fixtures/f10_verify_email_mismatch.json'; // T-54
import authBusy from './fixtures/f10_auth_busy.json';
import adminDisable from './fixtures/f10_admin_disable.json';
import adminDisableSelf from './fixtures/f10_admin_disable_self.json';
import adminEnable from './fixtures/f10_admin_enable.json';
import adminForbidden from './fixtures/f10_admin_forbidden.json';
import adminQuotas from './fixtures/f10_admin_quotas.json';
import adminReauthRequired from './fixtures/f10_admin_reauth_required.json';
import adminSettings from './fixtures/f10_admin_settings.json';
import adminSettingsClosed from './fixtures/f10_admin_settings_closed.json';
import adminUsage from './fixtures/f10_admin_usage.json';
import adminUsers from './fixtures/f10_admin_users.json';
import codeInvalid from './fixtures/f10_code_invalid.json';
import codeLoginOk from './fixtures/f10_code_login_ok.json';
import codeRequestOverLimit from './fixtures/f10_code_request_over_limit.json';
import codeRequested from './fixtures/f10_code_requested.json';
import codeTooMany from './fixtures/f10_code_too_many.json';
import config from './fixtures/f10_config.json';
import configClosed from './fixtures/f10_config_closed.json';
import configTurnstile from './fixtures/f10_config_turnstile.json';
import configLegacyLaunch from './fixtures/f10_config_legacy_launch.json';
import configLegacyLocal from './fixtures/f10_config_legacy_local.json';
import csrfFailed from './fixtures/f10_csrf_failed.json';
import deleteInvalid from './fixtures/f10_delete_invalid.json';
import deleteOk from './fixtures/f10_delete_ok.json';
import legal from './fixtures/f10_legal.json';
import loginDisabled from './fixtures/f10_login_disabled.json';
import loginInvalid from './fixtures/f10_login_invalid.json';
import loginOk from './fixtures/f10_login_ok.json';
import loginThrottled from './fixtures/f10_login_throttled.json';
import logout from './fixtures/f10_logout.json';
import meAdmin from './fixtures/f10_me_admin.json';
import meAfterDelete from './fixtures/f10_me_after_delete.json';
import meAfterResetOldSession from './fixtures/f10_me_after_reset_old_session.json';
import meAfterVerify from './fixtures/f10_me_after_verify.json';
import meAnonymous from './fixtures/f10_me_anonymous.json';
import meCodeOnly from './fixtures/f10_me_code_only.json';
import meDisabledSession from './fixtures/f10_me_disabled_session.json';
import meNamed from './fixtures/f10_me_named.json';
import meUser from './fixtures/f10_me_user.json';
import meWithProject from './fixtures/f10_me_with_project.json';
import passwordChangeInvalid from './fixtures/f10_password_change_invalid.json';
import passwordChangeTooShort from './fixtures/f10_password_change_too_short.json';
import passwordChanged from './fixtures/f10_password_changed.json';
import passwordCreateNoCode from './fixtures/f10_password_create_no_code.json';
import passwordFirstOk from './fixtures/f10_password_first_ok.json';
import passwordFirstTooCommon from './fixtures/f10_password_first_too_common.json';
import passwordFirstTooShort from './fixtures/f10_password_first_too_short.json';
import projectOfOtherUser from './fixtures/f10_project_of_other_user.json';
import projectQuota from './fixtures/f10_project_quota.json';
import projectsAnonymous from './fixtures/f10_projects_anonymous.json';
import projectsList from './fixtures/f10_projects_list.json';
import projectsOtherUser from './fixtures/f10_projects_other_user.json';
import proxiedRequest from './fixtures/f10_proxied_request.json';
import reauthInvalid from './fixtures/f10_reauth_invalid.json';
import reauthOk from './fixtures/f10_reauth_ok.json';
import resendAccepted from './fixtures/f10_resend_accepted.json';
import resetInvalid from './fixtures/f10_reset_invalid.json';
import resetOk from './fixtures/f10_reset_ok.json';
import resetRequested from './fixtures/f10_reset_requested.json';
import resetRequestedUnknown from './fixtures/f10_reset_requested_unknown.json';
import resetTooShort from './fixtures/f10_reset_too_short.json';
import sessionLaunchDisabled from './fixtures/f10_session_launch_disabled.json';
import signupAccepted from './fixtures/f10_signup_accepted.json';
import signupClosed from './fixtures/f10_signup_closed.json';
import signupInvalidEmail from './fixtures/f10_signup_invalid_email.json';
import signupFull from './fixtures/f10_signup_full.json';
import signupPasswordRejected from './fixtures/f10_signup_password_rejected.json';
import signupTermsRejected from './fixtures/f10_signup_terms_rejected.json';
import uploadTooLarge from './fixtures/f10_upload_too_large.json';
import verifyInvalid from './fixtures/f10_verify_invalid.json';
import verifyOk from './fixtures/f10_verify_ok.json';
import verifyPeek from './fixtures/f10_verify_peek.json';
import verifyPeekInvalid from './fixtures/f10_verify_peek_invalid.json';
import verifyPeekOther from './fixtures/f10_verify_peek_other.json';
import verifySignedInAsOther from './fixtures/f10_verify_signed_in_as_other.json';
import verifyTermsOutdated from './fixtures/f10_verify_terms_outdated.json';
import resetPeek from './fixtures/f10_reset_peek.json';
import resetSignedInAsOther from './fixtures/f10_reset_signed_in_as_other.json';

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 기록한 JSON (상태 + 본문); 쓰는 곳에서 형식을 정한다
const r = (x: unknown) => x as Recorded<any>;

export const fx10 = {
  adminInvites: r(adminInvites),
  configMailOut: r(configMailOut),
  configInvite: r(configInvite),
  signupInviteRequired: r(signupInviteRequired),
  verifyEmailRequired: r(verifyEmailRequired),
  verifyEmailMismatch: r(verifyEmailMismatch),
  adminAudit: r(adminAudit),
  authBusy: r(authBusy),
  adminDisable: r(adminDisable),
  adminDisableSelf: r(adminDisableSelf),
  adminEnable: r(adminEnable),
  adminForbidden: r(adminForbidden),
  adminQuotas: r(adminQuotas),
  adminReauthRequired: r(adminReauthRequired),
  adminSettings: r(adminSettings),
  adminSettingsClosed: r(adminSettingsClosed),
  adminUsage: r(adminUsage),
  adminUsers: r(adminUsers),
  codeInvalid: r(codeInvalid),
  codeLoginOk: r(codeLoginOk),
  codeRequestOverLimit: r(codeRequestOverLimit),
  codeRequested: r(codeRequested),
  codeTooMany: r(codeTooMany),
  config: r(config),
  configClosed: r(configClosed),
  configTurnstile: r(configTurnstile),
  configLegacyLaunch: r(configLegacyLaunch),
  configLegacyLocal: r(configLegacyLocal),
  csrfFailed: r(csrfFailed),
  deleteInvalid: r(deleteInvalid),
  deleteOk: r(deleteOk),
  legal: r(legal),
  loginDisabled: r(loginDisabled),
  loginInvalid: r(loginInvalid),
  loginOk: r(loginOk),
  loginThrottled: r(loginThrottled),
  logout: r(logout),
  meAdmin: r(meAdmin),
  meAfterDelete: r(meAfterDelete),
  meAfterResetOldSession: r(meAfterResetOldSession),
  meAfterVerify: r(meAfterVerify),
  meAnonymous: r(meAnonymous),
  meCodeOnly: r(meCodeOnly),
  meDisabledSession: r(meDisabledSession),
  meNamed: r(meNamed),
  meUser: r(meUser),
  meWithProject: r(meWithProject),
  passwordChangeInvalid: r(passwordChangeInvalid),
  passwordChangeTooShort: r(passwordChangeTooShort),
  passwordChanged: r(passwordChanged),
  passwordCreateNoCode: r(passwordCreateNoCode),
  passwordFirstOk: r(passwordFirstOk),
  passwordFirstTooCommon: r(passwordFirstTooCommon),
  passwordFirstTooShort: r(passwordFirstTooShort),
  projectOfOtherUser: r(projectOfOtherUser),
  projectQuota: r(projectQuota),
  projectsAnonymous: r(projectsAnonymous),
  projectsList: r(projectsList),
  projectsOtherUser: r(projectsOtherUser),
  proxiedRequest: r(proxiedRequest),
  reauthInvalid: r(reauthInvalid),
  reauthOk: r(reauthOk),
  resendAccepted: r(resendAccepted),
  resetInvalid: r(resetInvalid),
  resetOk: r(resetOk),
  resetRequested: r(resetRequested),
  resetRequestedUnknown: r(resetRequestedUnknown),
  resetTooShort: r(resetTooShort),
  sessionLaunchDisabled: r(sessionLaunchDisabled),
  signupAccepted: r(signupAccepted),
  signupClosed: r(signupClosed),
  signupInvalidEmail: r(signupInvalidEmail),
  signupFull: r(signupFull),
  signupPasswordRejected: r(signupPasswordRejected),
  signupTermsRejected: r(signupTermsRejected),
  uploadTooLarge: r(uploadTooLarge),
  verifyInvalid: r(verifyInvalid),
  verifyOk: r(verifyOk),
  verifyPeek: r(verifyPeek),
  verifyPeekInvalid: r(verifyPeekInvalid),
  verifyPeekOther: r(verifyPeekOther),
  verifySignedInAsOther: r(verifySignedInAsOther),
  verifyTermsOutdated: r(verifyTermsOutdated),
  resetPeek: r(resetPeek),
  resetSignedInAsOther: r(resetSignedInAsOther),
};
