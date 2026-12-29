# Fit one model and write its raw results.   Rscript R/fit.R <m0_acc|m0_len|m1|m2|m3> [subset fraction] [pathfinder|sampling] [prior]
# Outputs: fits/<name>.rds and results/brms/<name>.txt (summary, diagnostics, timing).
source("R/setup.R")
a <- commandArgs(TRUE)
name <- a[1]; frac <- if (length(a) > 1) as.numeric(a[2]) else 1; algo <- if (length(a) > 2) a[3] else "sampling"
prior_only <- length(a) > 3 && a[4] == "prior"
dat <- if (frac < 1) subset_items(frac) else list(acc = acc, len = len)
s <- spec(name, dat$acc, dat$len)
tag <- paste0(name, if (frac < 1) paste0("_sub", frac * 100) else "", if (algo != "sampling") paste0("_", algo) else "",
              if (prior_only) "_prior" else "", if (len_samples < 4 && !name %in% c("m0_acc", "m1", "m1b")) paste0("_len", len_samples) else "")
validate_prior(s$prior, s$f, data = s$data, family = s$family)        # errors if a prior names a parameter that does not exist
t0 <- Sys.time()
args <- list(formula = s$f, data = s$data, prior = s$prior, init = 0, seed = 2027, file = file.path("fits", tag),
             sample_prior = if (prior_only) "only" else "no", algorithm = algo, refresh = 200)
if (!is.null(s$family)) args$family <- s$family
if (algo == "sampling") args <- c(args, list(chains = 4, cores = 4, threads = threading(4), iter = 2000,
                                           control = list(adapt_delta = 0.9)))
fit <- do.call(brm, args)
mins <- as.numeric(difftime(Sys.time(), t0, units = "mins"))

sink(file.path("results/brms", paste0(tag, ".txt")))
cat("Model", tag, "| rows:", nrow(s$data), "| minutes:", round(mins, 1), "| brms", as.character(packageVersion("brms")), "\n\n")
print(summary(fit))
if (algo == "sampling") {
  np <- nuts_params(fit)
  rh <- rhat(fit); ne <- neff_ratio(fit)
  cat("\nDIAGNOSTICS: divergences", sum(subset(np, Parameter == "divergent__")$Value),
      "| max R-hat", round(max(rh, na.rm = TRUE), 4), "| min ESS ratio", round(min(ne, na.rm = TRUE), 3), "\n")
  ps <- posterior::summarise_draws(as_draws_df(fit), "rhat", "ess_bulk", "ess_tail")
  cat("parameters with R-hat > 1.01:", sum(ps$rhat > 1.01, na.rm = TRUE), "| ESS bulk < 400:", sum(ps$ess_bulk < 400, na.rm = TRUE),
      "| ESS tail < 400:", sum(ps$ess_tail < 400, na.rm = TRUE), "\n")
}
sink()
cat(readLines(file.path("results/brms", paste0(tag, ".txt"))), sep = "\n")
