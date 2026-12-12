/** The Scheme Families whose scores rest wholly on generated signals (docs/indicator-catalogue.md,
 * "Generated signals"). Connected Supplier also has a real indicator, so its score carries no
 * badge: each of its generated results does. */
export const GENERATED_FAMILIES: ReadonlySet<string> = new Set([
  'restrictive_specification',
  'collusion',
  'price_anomaly',
])
