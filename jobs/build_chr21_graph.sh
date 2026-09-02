#!/bin/bash
#
#SBATCH -o log/%N.%j.out
#SBATCH -e log/%N.%j.err

#SBATCH --partition fast
#SBATCH --cpus-per-task 4
#SBATCH --mem 8GB

set -euo pipefail
cd /shared/projects/querytig/
source env.sh

./de-bruijn-graphs-benchmark/build_graphs/build_chr21.sh