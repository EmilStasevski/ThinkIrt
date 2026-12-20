# Headline quantities from a fitted accuracy model (m0_acc, m1, m2, m3).   R/run.sh R/report.R m1
# Writes results/brms/<name>_report.txt and <name>_ability.csv. "Ability" = logit of P(correct) on an average item
# (MATH level 3, item effects 0) averaged over the two budgets; "budget gain" = change in that logit from 2k to 16k tokens.
# L3_* / AIME_* = implied accuracy over all MATH level-3 / AIME-level (level_c = 1.5) items, i.e. averaged over item effects.
source("R/setup.R")
name <- commandArgs(TRUE)[1]
fit <- readRDS(file.path("fits", paste0(name, ".rds")))
models <- read.csv("configs/models.csv")
lp <- log10(models$active_params_b); models$log_params_c <- lp - mean(lp)
nd <- expand.grid(llm = models$short, hi_c = c(-0.5, 0.5), level_c = c(0, 1.5), stringsAsFactors = FALSE) |>
  left_join(models[c("short", "log_params_c")], by = c(llm = "short")) |>
  mutate(n = 1L, k = 0L, item = "new", is_acc = TRUE, is_len = FALSE, log_think = 0, cens = "none")
multi <- grepl("^m[23]", name)
lin <- if (multi) {
  posterior_linpred(fit, newdata = nd, re_formula = ~ (1 + hi_c | p | llm), resp = "k")
} else posterior_linpred(fit, newdata = nd, re_formula = ~ (1 + hi_c | llm))
L <- length(models$short); lo <- lin[, 1:L]; hi <- lin[, L + 1:L]
ab <- (lo + hi) / 2; gain <- hi - lo
# marginal accuracy: average over 200 new, simulated items per cell (item effects drawn from the fitted distribution)
ni <- 200
ndm <- nd[rep(seq_len(nrow(nd)), each = ni), ] |> mutate(item = paste0("new", rep(seq_len(ni), times = nrow(nd))))
ep <- posterior_epred(fit, newdata = ndm, allow_new_levels = TRUE, sample_new_levels = "gaussian", ndraws = 1000,
                      resp = if (multi) "k" else NULL)
cell <- rep(seq_len(nrow(nd)), each = ni)
pm <- sapply(seq_len(nrow(nd)), function(c) mean(ep[, cell == c]))
marg <- data.frame(L3_2k = pm[1:L], L3_16k = pm[L + 1:L], AIME_2k = pm[2 * L + 1:L], AIME_16k = pm[3 * L + 1:L])
q <- function(x) c(mean = mean(x), q5 = unname(quantile(x, .05)), q95 = unname(quantile(x, .95)))
tab <- data.frame(llm = models$short,
                  t(apply(ab, 2, q)) |> `colnames<-`(c("ability", "ability_q5", "ability_q95")),
                  t(apply(gain, 2, q)) |> `colnames<-`(c("gain_logit", "gain_q5", "gain_q95")),
                  marg,
                  p_gain_le_0 = colMeans(gain <= 0)) |> arrange(desc(ability))
write.csv(tab, file.path("results/brms", paste0(name, "_ability.csv")), row.names = FALSE)
P <- outer(1:L, 1:L, Vectorize(function(i, j) mean(ab[, i] > ab[, j])))
dimnames(P) <- list(models$short, models$short)
o <- order(-colMeans(ab))
sink(file.path("results/brms", paste0(name, "_report.txt")))
cat("Model", name, "| ability and budget gain (logit scale); implied accuracy over all MATH level-3 and all AIME-level items\n\n")
print(format(tab, digits = 3), row.names = FALSE)
cat("\nP(row model abler than column model):\n"); print(round(P[o, o], 2))
cat("\nVariance components and correlations:\n"); print(VarCorr(fit))
sink()
cat(readLines(file.path("results/brms", paste0(name, "_report.txt"))), sep = "\n")
