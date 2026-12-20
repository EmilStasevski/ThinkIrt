#!/usr/bin/env bash
# Environment for the brms scripts (conda env "brms", see analysis/README.md), then: R/run.sh R/fit.R m1
E=${BRMS_ENV:-$HOME/miniforge3/envs/brms}
export PATH=$E/bin:$PATH CMDSTAN=$E/bin/cmdstan
# conda-forge's rstan was built against TBB 2020; preload it if present (only needed to read the fit back into R)
[ -f "$HOME/miniforge3/envs/tbb2020/lib/libtbb.so.2" ] && export LD_PRELOAD=$HOME/miniforge3/envs/tbb2020/lib/libtbb.so.2
cd "$(dirname "$0")/.." && exec Rscript "$@"
