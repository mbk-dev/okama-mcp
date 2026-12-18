# Active fund performance

Expose Jensen's alpha and the information ratio from okama>=4.1.1 for assets and nested portfolios against a benchmark. Support expanding and rolling estimates (at least 12 months). For alpha accept zero by default, an effective annual decimal rate or monthly decimal returns keyed by YYYY-MM in the analysis currency. Never fill gaps with zero.

## Approaches

A summary alone hides changes over time. The approved approach adds get_index_alpha and get_information_ratio for latest values and bounded history, plot_index_alpha and plot_information_ratio for full PNG charts, and both latest metrics to get_benchmark_metrics. Preserve existing fields. Delegate calculations to okama and leave sourcing cash returns to the caller.
