// ESLint 설정 (flat config).
// 정확성 규칙: 화면은 통계를 계산·반올림·재형식화하지 않는다. 결과 표의 수는 서버가 만든 문자열을
// 그대로 보여 준다. 그래서 src/ 에서 toFixed·toPrecision·toLocaleString·Math.round·Intl.NumberFormat·
// parseFloat 를 금지하고, 행 수·파일 크기·진행률만 다루는 src/lib/counts.ts 만 예외로 둔다.
// 보안 규칙: dangerouslySetInnerHTML, innerHTML/outerHTML 대입, eval 류 금지.
import js from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export const NUMBER_FORMAT_ALLOWLIST = ['src/lib/counts.ts'];

const bannedNumberProperties = [
  {
    property: 'toFixed',
    message: '통계 수를 화면에서 형식화하지 않는다 (서버 문자열 사용, 개수는 src/lib/counts.ts).',
  },
  { property: 'toPrecision', message: '통계 수를 화면에서 형식화하지 않는다 (서버 문자열 사용).' },
  { property: 'toLocaleString', message: '수 형식화는 src/lib/counts.ts 에서만.' },
  { object: 'Math', property: 'round', message: '반올림은 src/lib/counts.ts 에서만 (개수·크기·진행률).' },
  { object: 'Intl', property: 'NumberFormat', message: '수 형식화는 src/lib/counts.ts 에서만.' },
  {
    object: 'Number',
    property: 'parseFloat',
    message: 'parseFloat 금지 (셀 입력은 src/lib/cells.ts 의 엄격한 해석).',
  },
  { object: 'window', property: 'eval', message: 'eval 금지.' },
];

const bannedSyntax = [
  {
    selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
    message: 'dangerouslySetInnerHTML 금지: 서버 문자열은 언제나 텍스트로 그린다.',
  },
  {
    selector: 'AssignmentExpression[left.property.name=/^(innerHTML|outerHTML)$/]',
    message: 'innerHTML/outerHTML 대입 금지.',
  },
  {
    selector: "CallExpression[callee.property.name='insertAdjacentHTML']",
    message: 'insertAdjacentHTML 금지.',
  },
  { selector: "NewExpression[callee.name='Function']", message: 'new Function 금지.' },
];

// 화면 문자열은 src/i18n/ko.ts 한 곳에 둔다 (컴포넌트에 한글·영문 문구를 직접 쓰지 않음).
const noHardCodedText = {
  selector: 'JSXText[value=/[A-Za-z\\u3131-\\uD79D]/]',
  message: '화면 문자열은 src/i18n/ko.ts 에 둔다.',
};

export default tseslint.config(
  { ignores: ['dist/**', 'node_modules/**', 'src/api/schema.d.ts', 'coverage/**'] },
  js.configs.recommended,
  ...tseslint.configs.strict,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: { globals: { ...globals.browser } },
    rules: {
      'no-eval': 'error',
      'no-implied-eval': 'error',
      'no-new-func': 'error',
      'no-restricted-globals': [
        'error',
        { name: 'parseFloat', message: 'parseFloat 금지 (통계 수를 화면에서 다루지 않음).' },
        { name: 'eval', message: 'eval 금지.' },
      ],
      'no-restricted-properties': ['error', ...bannedNumberProperties],
      'no-restricted-syntax': ['error', ...bannedSyntax],
      'no-console': 'error',
      // 배열 색인·조회 결과는 noUncheckedIndexedAccess 로 검사하고, 확인한 곳에서만 ! 를 쓴다.
      '@typescript-eslint/no-non-null-assertion': 'off',
    },
  },
  {
    files: ['src/components/**/*.tsx', 'src/pages/**/*.tsx', 'src/App.tsx', 'src/routes.tsx'],
    rules: { 'no-restricted-syntax': ['error', ...bannedSyntax, noHardCodedText] },
  },
  {
    files: NUMBER_FORMAT_ALLOWLIST,
    rules: {
      'no-restricted-properties': ['error', ...bannedNumberProperties.filter((r) => r.property === 'eval')],
      'no-restricted-globals': ['error', { name: 'eval', message: 'eval 금지.' }],
    },
  },
  {
    files: ['src/**/*.test.{ts,tsx}', 'src/test/**'],
    rules: {
      'no-restricted-syntax': ['error', ...bannedSyntax],
      '@typescript-eslint/no-non-null-assertion': 'off',
    },
  },
  {
    files: ['scripts/**/*.mjs', 'eslint.config.js', 'vite.config.ts'],
    languageOptions: { globals: { ...globals.node } },
    rules: { 'no-console': 'off' },
  },
);
