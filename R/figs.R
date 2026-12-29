# Figures and model comparison for the slides.   R/run.sh R/figs.R
# Needs fits/m0_acc.rds, fits/m1.rds; uses fits/m1b.rds and fits/m0_acc_prior.rds when present.
# Writes slides/fig/*.pdf and results/brms/compare_loo.txt, results/brms/ppc_level_budget.csv.
source("R/setup.R")
suppressPackageStartupMessages({library(ggplot2); library(loo); library(tidyr)})
dir.create("slides/fig", recursive = TRUE, showWarnings = FALSE)
theme_set(theme_bw(base_size = 11))
models <- read.csv("configs/models.csv")
rd <- function(n) if (file.exists(f <- file.path("fits", paste0(n, ".rds")))) readRDS(f)
fits <- Filter(Negate(is.null), list(m0_acc = rd("m0_acc"), m1 = rd("m1"), m1b = rd("m1b")))
lvl <- function(l) factor(ifelse(l == 6, "AIME", paste0("L", l)), levels = c(paste0("L", 1:5), "AIME"))

# ---- 1. data: observed accuracy by difficulty and budget, one line per model ----
obs <- acc |> group_by(llm, level, budget) |> summarise(p = sum(k) / sum(n), .groups = "drop")
g <- ggplot(obs, aes(lvl(level), p, colour = llm, group = interaction(llm, budget), linetype = factor(budget))) +
  geom_line() + geom_point(size = 1) +
  labs(x = "difficulty (MATH level 1-5, AIME)", y = "share correct", colour = "model", linetype = "thinking budget")
ggsave("slides/fig/data_acc.pdf", g, width = 6.5, height = 3.6)

lenobs <- len |> mutate(capped = cens == "right")
g <- ggplot(lenobs, aes(lvl(level), think, fill = factor(budget))) + geom_boxplot(outlier.size = .2) + scale_y_log10() +
  facet_wrap(~ llm, nrow = 2) + labs(x = "difficulty", y = "thinking tokens (log scale)", fill = "budget") +
  theme(axis.text.x = element_text(size = 7))
ggsave("slides/fig/data_len.pdf", g, width = 7, height = 3.8)

# ---- 2. model comparison: PSIS-LOO over model x item x budget cells ----
L <- lapply(fits, loo)
sink("results/brms/compare_loo.txt")
for (n in names(L)) { cat("==", n, "\n"); print(L[[n]]) }
cat("\nloo_compare (elpd_diff relative to the best model):\n"); print(loo_compare(L))
sink()

# ---- 3. posterior predictive check: share correct by difficulty x budget, observed vs replicated ----
ppc <- bind_rows(lapply(names(fits), function(n) {
  yr <- posterior_predict(fits[[n]], ndraws = 400)
  cell <- interaction(acc$level, acc$budget, drop = TRUE)
  rep <- apply(yr, 1, function(y) tapply(y, cell, sum) / tapply(acc$n, cell, sum))
  ob <- tapply(acc$k, cell, sum) / tapply(acc$n, cell, sum)
  data.frame(model = n, cell = names(ob), obs = ob, mean = rowMeans(rep),
             q5 = apply(rep, 1, quantile, .05), q95 = apply(rep, 1, quantile, .95))
})) |> separate(cell, c("level", "budget"), sep = "\\.", convert = TRUE)
write.csv(ppc, "results/brms/ppc_level_budget.csv", row.names = FALSE)
g <- ggplot(ppc, aes(lvl(level), mean, colour = model)) +
  geom_pointrange(aes(ymin = q5, ymax = q95), position = position_dodge(.5), size = .25) +
  geom_point(aes(y = obs), colour = "black", shape = 4, size = 2.5) + facet_wrap(~ factor(paste("budget", budget), levels = c("budget 2048", "budget 16384"))) +
  labs(x = "difficulty", y = "share correct", colour = "fitted model",
       caption = "x = observed; points and bars = posterior predictive mean and 90 % interval")
ggsave("slides/fig/ppc_level_budget.pdf", g, width = 6.5, height = 3.2)

# ---- 4. abilities and budget gains (m1 or m1b) ----
best <- if (file.exists("results/brms/m1b_ability.csv")) "m1b" else "m1"
ab <- read.csv(file.path("results/brms", paste0(best, "_ability.csv"))) |>
  mutate(llm = factor(llm, levels = rev(llm)))
g1 <- ggplot(ab, aes(ability, llm)) + geom_pointrange(aes(xmin = ability_q5, xmax = ability_q95), size = .3) +
  labs(x = "ability (logit, average item)", y = NULL)
g2 <- ggplot(ab, aes(gain_logit, llm)) + geom_pointrange(aes(xmin = gain_q5, xmax = gain_q95), size = .3) +
  labs(x = "gain from 8x thinking (logit)", y = NULL)
ggsave("slides/fig/ability.pdf", g1, width = 3.4, height = 2.8)
ggsave("slides/fig/gain.pdf", g2, width = 3.4, height = 2.8)

# ---- 5. prior predictive check of m0_acc: implied share correct per cell ----
pf <- rd("m0_acc_prior")
if (!is.null(pf)) {
  yp <- posterior_predict(pf, ndraws = 200) / acc$n
  d <- data.frame(p = as.vector(yp[, sample(ncol(yp), 2000)]))
  g <- ggplot(d, aes(p)) + geom_histogram(bins = 30, fill = "grey60", colour = "white") +
    labs(x = "prior predictive share correct (k / 4) per cell", y = "count")
  ggsave("slides/fig/prior_pred.pdf", g, width = 4.5, height = 2.8)
}
cat(readLines("results/brms/compare_loo.txt"), sep = "\n")
print(ppc)
