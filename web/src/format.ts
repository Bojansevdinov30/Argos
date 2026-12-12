import { useTranslation } from 'react-i18next'

// Chromium, and so Chrome, has no locale data for Macedonian or Albanian: Intl would
// format their amounts and dates in English. So the catalogues carry the separators,
// month names and patterns, and Intl is used only to find the time in Skopje, which
// needs no locale data.

// Dates are shown in the portal's own time zone, wherever the visitor is.
const PORTAL_TIME_ZONE = 'Europe/Skopje'
const MONTHS = [
  'january',
  'february',
  'march',
  'april',
  'may',
  'june',
  'july',
  'august',
  'september',
  'october',
  'november',
  'december',
] as const

const inSkopje = new Intl.DateTimeFormat('en-US', {
  timeZone: PORTAL_TIME_ZONE,
  year: 'numeric',
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** Amounts and dates written the way the visitor's language writes them. */
export function useFormat() {
  const { t } = useTranslation()

  /** An amount without its currency, e.g. "1.500.000,00" in Macedonian. */
  function amount(value: number): string {
    const [whole, cents] = Math.abs(value).toFixed(2).split('.')
    const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, t('format.thousandsSeparator'))
    return `${value < 0 ? '−' : ''}${grouped}${t('format.decimalSeparator')}${cents}`
  }

  /** A whole number with its sign, e.g. "+7" or "−236"; "0" for none. */
  function signed(value: number): string {
    return `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value)}`
  }

  /** A change in percent with its sign, e.g. "+5,36 %" in Macedonian. */
  function percent(value: number): string {
    return t('format.percent', { value: `${value > 0 ? '+' : ''}${amount(value)}` })
  }

  /** A share from 0 to 1, as a whole percentage without a sign, e.g. "60 %". */
  function share(value: number): string {
    return t('format.percent', { value: String(Math.round(value * 100)) })
  }

  /** An amount in denars, e.g. "1.500.000,00 ден." in Macedonian. */
  function denars(value: number): string {
    return t('format.denars', { amount: amount(value) })
  }

  /** An amount in denars, or "not known" when there is none. */
  function knownDenars(value: number | null): string {
    return value === null ? t('common.notKnown') : denars(value)
  }

  /** A moment, as the date and time in Skopje, e.g. "5 декември 2026 во 12:03". */
  function dateTime(iso: string): string {
    const parts = Object.fromEntries(
      inSkopje.formatToParts(new Date(iso)).map((part) => [part.type, part.value]),
    )
    return t('format.dateTime', {
      day: parts.day,
      month: t(`month.${MONTHS[Number(parts.month) - 1]}`),
      year: parts.year,
      time: `${parts.hour}:${parts.minute}`,
    })
  }

  /** A calendar day given as YYYY-MM-DD, e.g. "12 ноември 2026". */
  function date(day: string): string {
    const [year, month, dayOfMonth] = day.split('-').map(Number)
    return t('format.date', {
      day: dayOfMonth,
      month: t(`month.${MONTHS[month - 1]}`),
      year,
    })
  }

  return { amount, signed, percent, share, denars, knownDenars, dateTime, date }
}
