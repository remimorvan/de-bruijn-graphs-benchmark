#!/bin/bash
#
#SBATCH -o log/%N.%j.out
#SBATCH -e log/%N.%j.err

#SBATCH --partition fast
#SBATCH --cpus-per-task 16
#SBATCH --mem 32GB

set -euo pipefail
cd /shared/projects/querytig/
source env.sh

python de-bruijn-graphs-benchmark/build_graphs/build_chr21.sh --threads $SLURM_CPUS_PER_TASK