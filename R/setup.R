# Shared setup for every brms script (plan §12). Run scripts from the repository root, e.g. Rscript R/fit.R m1
suppressPackageStartupMessages({library(brms); library(dplyr)})
options(brms.backend = "cmdstanr", mc.cores = 4)
dir.create("fits", showWarnings = FALSE)
dir.create("results/brms", showWarnings = FALSE, recursive = TRUE)

acc <- read.csv("analysis/data/acc.csv")
len <- read.csv("analysis/data/len.csv")
# Plan §12 fallback when length fits are too slow: keep only the first LEN_SAMPLES of the 4 traces per model x item x budget.
# On the 16-core laptop the full table (31,552 traces) needed ~5 h for m0_len alone.
len_samples <- as.integer(Sys.getenv("LEN_SAMPLES", "4"))
len <- filter(len, sample < len_samples)

# ---- priors and formulas, exactly as in the plan unless marked ----
pri_rasch <- c(prior(normal(0, 1.5), class = Intercept),
               prior(normal(0, 1),   class = b),
               prior(exponential(1), class = sd),
               prior(lkj(2),         class = cor))
f_m0_acc <- bf(k | trials(n) ~ 1 + hi_c + level_c + log_params_c + (1 + hi_c | llm) + (1 | item))

pri_len <- c(prior(normal(7.5, 1.5), class = Intercept),             # ~1,800 tokens; 100-30,000 plausible
             prior(normal(0, 0.5),   class = b),
             prior(exponential(1),   class = sd),
             prior(normal(-0.5, 0.5), class = Intercept, dpar = sigma),
             prior(exponential(1),   class = sd, dpar = sigma),
             prior(gamma(2, 0.1),    class = nu))
f_m0_len <- bf(log_think | cens(cens) ~ 1 + level_c + log_params_c + (1 | llm) + (1 | item), sigma ~ 1 + (1 | llm))

# M1: the plan's constant(1) on one SD of a correlated block is refused by brms, so the plan's fallback is used:
# mean log-discrimination fixed at 0 (no logalpha intercept), llm SD free with exponential(1).
f_m1 <- bf(k | trials(n) ~ exp(logalpha) * eta,
           eta      ~ 1 + hi_c + level_c + log_params_c + (1 + hi_c | llm) + (1 | i | item),
           logalpha ~ 0 + (1 | i | item),
           nl = TRUE)
pri_m1 <- c(prior(normal(0, 1.5), class = b, nlpar = eta, coef = Intercept),
            prior(normal(0, 1),   class = b, nlpar = eta),
            prior(exponential(1), class = sd, nlpar = eta),
            prior(exponential(2), class = sd, nlpar = logalpha),
            prior(lkj(2),         class = cor))

# M1b: M1 plus budget x difficulty (m0_acc / m1 overpredict AIME at 2k: the budget gain should grow with difficulty).
f_m1b <- bf(k | trials(n) ~ exp(logalpha) * eta,
            eta      ~ 1 + hi_c * level_c + log_params_c + (1 + hi_c | llm) + (1 | i | item),
            logalpha ~ 0 + (1 | i | item),
            nl = TRUE)

# M2: joint accuracy + censored length; |p| shares llm effects, |q| item effects. Same identification as M1.
make_d2 <- function(acc, len, censored = TRUE) {
  len2 <- if (censored) len else mutate(len, cens = "none")          # M3: capped traces treated as ended at the budget
  bind_rows(mutate(acc, is_acc = TRUE, is_len = FALSE, log_think = 0, cens = "none"),
            mutate(len2, is_acc = FALSE, is_len = TRUE, k = 0L, n = 1L, hi_c = 0))
}
f_acc <- bf(k | trials(n) + subset(is_acc) ~ exp(logalpha) * eta,
            eta      ~ 1 + hi_c + level_c + log_params_c + (1 + hi_c | p | llm) + (1 | q | item),
            logalpha ~ 0 + (1 | q | item),
            nl = TRUE, family = binomial())
f_len <- bf(log_think | cens(cens) + subset(is_len) ~ 1 + level_c + log_params_c + (1 | p | llm) + (1 | q | item),
            sigma ~ 1 + (1 | llm), family = student())
pri_m2 <- c(
  prior(normal(0, 1.5), class = b,  nlpar = eta, resp = k, coef = Intercept),
  prior(normal(0, 1),   class = b,  nlpar = eta, resp = k),
  prior(exponential(1), class = sd, nlpar = eta, resp = k),
  prior(exponential(2), class = sd, nlpar = logalpha, resp = k),
  prior(normal(7.5, 1.5), class = Intercept, resp = logthink),
  prior(normal(0, 0.5),   class = b,  resp = logthink),
  prior(exponential(1),   class = sd, resp = logthink),
  prior(normal(-0.5, 0.5), class = Intercept, dpar = sigma, resp = logthink),
  prior(exponential(1),   class = sd, dpar = sigma, resp = logthink),
  prior(gamma(2, 0.1),    class = nu, resp = logthink),
  prior(lkj(2),           class = cor))

spec <- function(name, acc, len) switch(name,
  m0_acc = list(f = f_m0_acc, data = acc, family = binomial(), prior = pri_rasch),
  m0_len = list(f = f_m0_len, data = len, family = student(), prior = pri_len),
  m1     = list(f = f_m1, data = acc, family = binomial(), prior = pri_m1),
  m1b    = list(f = f_m1b, data = acc, family = binomial(), prior = pri_m1),
  m2     = list(f = f_acc + f_len + set_rescor(FALSE), data = make_d2(acc, len), family = NULL, prior = pri_m2),
  m3     = list(f = f_acc + f_len + set_rescor(FALSE), data = make_d2(acc, len, censored = FALSE), family = NULL, prior = pri_m2),
  stop("unknown model ", name))

subset_items <- function(frac, seed = 2027) {      # the plan's 20 % item subset, same items in both tables
  set.seed(seed); it <- sample(unique(acc$item), round(frac * length(unique(acc$item))))
  list(acc = filter(acc, item %in% it), len = filter(len, item %in% it))
}
