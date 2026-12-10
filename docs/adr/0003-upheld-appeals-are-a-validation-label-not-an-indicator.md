# Upheld appeals are a validation label, not a Risk Indicator

We have no ground truth for corruption. Our validation label is therefore a proxy: State Appeals Commission decisions that upheld an appeal, joined to Tenders by notice number, with the outcome extracted from the decision text. We measure recall at top-k% on a time-based split. To keep that measurement honest, appeals are never used as an input. Neither appeal counts nor appeal outcomes may become a Risk Indicator or a model feature, even though "Buyer with many upheld appeals" looks like an obvious indicator. If we used them as inputs, the evaluation would only measure how well we predict data we already fed in.

## Consequences

- Cancellations, Annexes and negative references remain available as Risk Indicators. Only appeals are reserved for validation.
- If appeals ever become an indicator, the validation label has to change too, and every past evaluation number becomes invalid.
