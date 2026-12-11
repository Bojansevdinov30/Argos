import 'i18next'
import type mk from './locales/mk.json'

// Type-check every t('key') against the Macedonian catalogue: a typo is a build error.
declare module 'i18next' {
  interface CustomTypeOptions {
    defaultNS: 'translation'
    resources: { translation: typeof mk }
  }
}
