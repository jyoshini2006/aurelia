# Descriptive statistics

## Mean, median and spread
The mean is the arithmetic average of valid numeric values. The median is the 50th percentile and is less sensitive to extreme values. The sample standard deviation uses n − 1 in the denominator. Report the number of valid observations with every summary because missing and non-numeric values are excluded from numeric calculations.

## Skewness and kurtosis
Skewness measures asymmetry around the mean. Positive skew means a longer right tail. Kurtosis describes tail heaviness relative to a normal distribution. Small samples make both measures unstable.

# Correlation

## Pearson correlation
Pearson's r measures the strength of a linear association between two numeric variables. It ranges from −1 to 1. It is sensitive to outliers and does not detect non-linear relationships. A low p-value only indicates that the observed linear association is unlikely under the null hypothesis of zero correlation.

## Spearman and Kendall correlation
Spearman's rho and Kendall's tau are rank-based measures. Use them for monotonic but non-linear associations or when outliers are present. A large difference between Pearson and Spearman results can indicate that extreme observations drive the linear result.

## Association is not causation
Correlation and regression describe associations in observed data. They do not prove that one variable causes another. Confounding, reverse causation and selection effects must be considered before making causal claims.

# Hypothesis testing

## Welch two-sample t-test
The Welch t-test compares two independent group means without assuming equal variances. The null hypothesis is that the two population means are equal. Report group sizes, group means, mean difference, test statistic, degrees of freedom, p-value, confidence interval and an effect size such as Cohen's d or Hedges' g.

## One-way ANOVA
One-way ANOVA compares means across three or more independent groups. It assumes independent observations, approximately normal residuals within groups and similar variances. A significant F-test says at least one group mean differs; it does not identify which pair differs without post-hoc testing.

## Mann–Whitney U and Kruskal–Wallis
The Mann–Whitney U test compares two independent groups using ranks and is suitable for ordinal data or when normality is doubtful. Kruskal–Wallis extends the rank approach to three or more groups. These tests compare distributions or stochastic dominance; reporting them as tests of medians alone requires an additional shape assumption.

## Chi-square and Fisher exact tests
The chi-square test of independence evaluates association between two categorical variables in a contingency table. Fisher's exact test is suitable for small expected counts. Cramér's V reports effect size for chi-square. These tests require a contingency-table workflow and must not be applied to a single numeric outcome.

## P-values and multiple testing
A p-value measures how compatible the observed data are with the null hypothesis under the test assumptions. It is not the probability that the null hypothesis is true. Multiple comparisons increase false-positive risk; apply Holm or Benjamini–Hochberg correction when testing many hypotheses.

# Regression

## Ordinary least squares
OLS estimates coefficients that minimise the sum of squared residuals. Report coefficients with confidence intervals, R², adjusted R², sample size and model F-test. Coefficients describe the expected change in the outcome per one-unit change in a predictor, holding other included predictors constant.

## Regression diagnostics
Check linearity (e.g. Ramsey RESET), residual normality, homoscedasticity (Breusch–Pagan), residual independence (Durbin–Watson for ordered data), multicollinearity (VIF) and influential observations (Cook's distance). A violated assumption does not automatically make coefficients wrong, but it limits inference and should trigger a warning or a different model.

## Regularized regression
Ridge adds an L2 penalty and shrinks coefficients to reduce variance. Lasso adds an L1 penalty and can set coefficients to zero. Regularized coefficients do not have the classical OLS p-values. Use validation data and report the penalty strength.

# Time-series forecasting

## Chronological evaluation
Time-series models must be trained on earlier observations and evaluated on later observations. Random train/test splits leak future information. Compare every model with a naive baseline.

## Forecast error metrics
MAE is the mean absolute error in the original units. RMSE penalises large errors more strongly. MAPE is the mean absolute percentage error and is undefined or unstable when actual values are near zero. Lower is better for all three.

## Prediction intervals
A prediction interval expresses uncertainty for an individual future observation. Wider intervals indicate more uncertainty. They depend on model assumptions and do not cover every source of real-world uncertainty.
