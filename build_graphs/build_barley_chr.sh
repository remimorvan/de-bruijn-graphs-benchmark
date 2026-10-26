#! /bin/bash
set -euo pipefail

# ---
# Builds the de Bruijn graph (DBG) of one barley chromosome in every line of
# LINES_<id>, one colour each, Morex V3 (RefSeq) first, colours it with
# utils/shard_color.py (one shard per core, at most one per line and 19 in
# all, or $BARLEY_SHARDS), and annotates the Morex V3 copy with its GFF exons.
# Takes as input a chromosome [1-7]H; only 1H is pinned.
# With --name, only prints the graph's name.
# Downloads into its temporary directory the chromosomes (NCBI E-utilities, by
# versioned accession) and the Morex V3 GFF, and checks the length and MD5 of
# each chromosome, and the MD5 of the GFF.
# The graph, barley_chr<id>_k31_f1, is stored in ~/.vizitig/data as a SQLite database.
# The times of its steps, and the error if it fails, go to ~/.vizitig/data/.<graph>.log.
# ---

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

# Colour, NCBI assembly, accession of its chromosome 1H (RefSeq for Morex V3,
# whose GFF names it so), its length, and the MD5 of the FASTA E-utilities
# returned for it on 2026-10-23 (Morex V3 and the 37 lines first pinned) or
# 2026-10-26 (the others).
LINES_1H=(
	"MorexV3                 GCF_904849725.1 NC_058518.1 516505932 421acae3244c801a3bde409d385fccfb"
	"cv_Barke                GCA_949782835.1 OX459902.1  517902124 43cd5f6ef3d90972cf95cd54e549d34a"
	"cv_Bonus                GCA_949782845.1 OX459916.1  515585745 862ed59a6c0eff338219975b2b1a6455"
	"cv_Aizu6                GCA_949782985.1 OX459909.1  521079582 fb81ace66ee7941f1c33909130fad5f1"
	"10TJ18                  GCA_949783005.1 OX459923.1  520725066 a47500ca86a386a2f2062389dc7e946e"
	"cv_Akashinriki          GCA_949783095.1 OX459930.1  523218450 a191241650ef6e7470784bfe29aac61d"
	"cv_Bowman               GCA_949783105.1 OX460054.1  517292502 a91a93676f2d9648c2b68f5a350aeeeb"
	"cv_Maximus              GCA_949783115.1 OX460075.1  520902061 73c6f93119d33316ddea39eed154170a"
	"FT880                   GCA_949783125.1 OX460047.1  518887001 f5be503aaeb2f30cca4d584d0ed18b5e"
	"cv_RGT_Planet           GCA_949783135.1 OX459977.1  519349950 191ca156a509d75ce36987f186057cc8"
	"cv_Chikurin_Ibaraki1    GCA_949783145.1 OX460019.1  518331640 352bf41ce411f42767bfecd9cf364051"
	"FT67                    GCA_949783155.1 OX460089.1  535262788 c8942eabd5b45837e29a4fdff6184b46"
	"cv_Golden_Melon         GCA_949783165.1 OX460067.1  519024526 b28834990e7f798d7c776f442c0287b8"
	"FT144                   GCA_949783175.1 OX460026.1  532974690 db1edbcb4f9694e1bc4853f25c05e53b"
	"cv_Golden_Promise       GCA_949783185.1 OX460033.1  516520956 fc7426c3d67a446b2b286c2d7bbdd4fd"
	"cv_Chiba_ZDM02064       GCA_949783195.1 OX460068.1  526310788 a922eeec96b3d3719952dacafb571b09"
	"FT11_B1K_04_12          GCA_949783205.1 OX459970.1  530821096 29e888f8714c543d1a824ddc794df153"
	"FT628                   GCA_949783215.1 OX460082.1  517464799 9dfd19f4ca644067c64bc38f61b362c5"
	"FT286                   GCA_949783225.1 OX460040.1  520960447 a8bc73a95bf8478adcd753c5b20d76f6"
	"cv_Du_Li_Huang_ZDM01467 GCA_949783235.1 OX460012.1  522966862 79f137902744aebbff7f802fb9297aa2"
	"FT262                   GCA_949783245.1 OX460005.1  521019562 c654ae14ff8f5315191cfa372a40ac85"
	"FT333                   GCA_949783255.1 OX459991.1  516612726 254d2aa73131f2ec2293c9c6d42acd70"
	"cv_Foma                 GCA_949783265.1 OX459984.1  520888013 13940b98beedca39b65c5f4a15423f4d"
	"cv_Hockett              GCA_949783275.1 OX459998.1  515709737 f1d37c682168af757a37ae2a935e20a5"
	"HOR_2180                GCA_949783285.1 OX460117.1  517928713 6be690e308748221746e04ebccf51b9d"
	"HOR_13942               GCA_949783295.1 OX460096.1  522786484 87bc1f721218a487cf7c4dee9ada518e"
	"HOR_21256               GCA_949783305.1 OX460124.1  525655293 005e134630b47dbf197d506840877df5"
	"HOR_6220                GCA_949783315.1 OX460138.1  520045545 9c21dbe282f23c53feb64c7d9b9ee73f"
	"HOR_7172                GCA_949783325.1 OX460166.1  519759058 be7d361f3d672bb5a4836f4df653d4b6"
	"HOR_14273               GCA_949783335.1 OX460257.1  561751373 9794ce692182bcf84bb816744ad75d9e"
	"HOR_4224                GCA_949783345.1 OX460278.1  516360598 820f71cf5226d5d07ed8f21317cac71a"
	"HOR_14061               GCA_949783355.1 OX460180.1  515443273 3b945bbfb6f64b495a4e96bfada5cff7"
	"HOR_14121               GCA_949783365.1 OX460187.1  523454866 9baa477a713aa40e2be6cdca63db8d0a"
	"HOR_21595               GCA_949783375.1 OX460243.1  525410090 ba747da179b65c0b6ef67392200c547b"
	"HOR_13663               GCA_949783385.1 OX460152.1  521099473 23a3cbe9b438fc4266b63babb64d8049"
	"HOR_13821               GCA_949783395.1 OX460173.1  527482853 74156f8576a71cf9b23156817fbe1806"
	"HOR_19184               GCA_949783405.1 OX460215.1  521588016 35f9d50c988df9bf724862670aff9c35"
	"HOR_3365                GCA_949783415.1 OX460306.1  522385343 d4401975244b34a36d2e08e3be3bf904"
	"HOR_495                 GCA_949783425.1 OX460285.1  521007172 8c324bc96b13f119cf7fab898e68b7d8"
	"HOR_21599               GCA_949783435.1 OX460264.1  523570906 7a73a998698c8e25fd36aa4a03453250"
	"HOR_21322               GCA_949783445.1 OX460159.1  517280455 5b6cc39291ca5a9711294f1175ba64ab"
	"HOR_13594               GCA_949783455.1 OX460299.1  520277344 80f09989bcd9eff63af3f135b1fb2ca0"
	"HOR_18321               GCA_949783465.1 OX460250.1  523665466 4cf48854a0445d3225bf3de75be3af88"
	"HOR_3474                GCA_949783475.1 OX460292.1  527625328 9b003f0da7b7101cbd620f5ad8898ec0"
	"HOR_2779                GCA_949783485.1 OX460208.1  520103116 5e2029bc8e39d5624035899811905c63"
	"HOR_3081                GCA_949783495.1 OX460145.1  522666417 21a17e7806b3bece09a97796d42f3518"
	"HOR_12184               GCA_949783505.1 OX460222.1  517909262 505a5655f3e83edd1de92f73e864a515"
	"HOR_10350               GCA_949783515.1 OX460194.1  517633270 efb6d577c40bb46dd61bdbce714e50c1"
	"HOR_10096               GCA_949783525.1 OX460271.1  519860118 46c706c166169ed214022b19d3f377d5"
	"HOR_1702                GCA_949783535.1 OX460201.1  522933788 c5959c0091045f2abb5e214e880e473f"
	"HOR_2830                GCA_949783545.1 OX460236.1  520869472 816e1579b6561f0ac6f2d190c1e5070c"
	"HOR_1168                GCA_949783555.1 OX460229.1  520737098 8b349a492223f6bd2d583153bb8914c7"
	"HOR_12541               GCA_949783565.1 OX460131.1  522820138 6342ecb885260395679c8d5e832a3376"
	"HOR_7385                GCA_949783575.1 OX460103.1  519834778 9962bd1570906dbf0951019a77caaf08"
	"HOR_10892               GCA_949783585.1 OX460110.1  523135642 309b70603b1c1ec383ca33dea25aebde"
	"HID357                  GCA_951341455.1 OX590748.1  521760062 7ee109181fc966c233c2c55864a4f314"
	"HID101                  GCA_951341475.1 OX590734.1  520479541 e8544f826a44485f22af83541d53d145"
	"HID249                  GCA_951341515.1 OX590762.1  519064071 9baca4ce9603b517a8eb1a46b1a9435e"
	"HID380                  GCA_951341805.1 OX590755.1  521007160 4fdfe227c2f5f96839c4cb1e1299d1ee"
	"HID055                  GCA_951341855.1 OX590741.1  519862256 0fa2608459ec9e2cb02caf786e620b9f"
	"HOR_7552                GCA_951815805.1 OX638653.1  525133463 fd9ef6a2b5d93e7659fb0dac3b32766f"
	"WBDC_207                GCA_951816575.1 OX638763.1  519806694 13bd5fc0b6adf95f6d3d842bc171e0bc"
	"WBDC_184                GCA_951816615.1 OX638812.1  528855042 2169a2134901d3ee8698775a7771dd28"
	"Igri                    GCA_951816695.1 OX638791.1  523553505 30975d0fec5c8231f20ffbbf678ea0f7"
	"HOR_8117                GCA_951816725.1 OX638756.1  520353376 1ba71c791a824a2830f5122a334396a5"
	"WBDC_199                GCA_951816745.1 OX638742.1  522014794 c70e453f54f615b33d69d7723f9193e5"
	"WBDC_237                GCA_951816835.1 OX638777.1  518364809 356521ddec968fd4553ca1ef1794c934"
	"HOR_9972                GCA_951816845.1 OX638819.1  518487512 aaef66630fef71e13b3254bffec5365e"
	"WBDC_133                GCA_951816855.1 OX638798.1  520365393 9046d8c20b186207f0eb9fd8f0d310e4"
	"OUN333                  GCA_951816885.1 OX638784.1  526252571 712c14ccbc17cb132c91456f84137cfb"
	"HOR_8148                GCA_951816905.1 OX638805.1  522172269 6c4d735dac4892c2f13797cf247fc07b"
	"WBDC_078                GCA_951816965.1 OX638770.1  518756967 f46c99e8f9949196f37d26fb45ef0d9e"
	"HOR_9043                GCA_951817035.1 OX638749.1  518127376 a288d7b9d8e0ed7fa0d0c18febe6db74"
	"WBDC_103                GCA_951817075.1 OX638826.1  525747031 a4eda9010d1aae385cf8c948c6c86d72"
	"WBDC_348                GCA_951817375.1 OX638875.1  522184041 17a04cc2e1aaf12293620d3e62812dff"
	"WBDC_349                GCA_951817435.1 OX638868.1  526546151 df3a7dbaf8ed6699dfad686d74392d6b"
)

NAME_ONLY=false
if [ "${1:-}" = --name ]; then
	NAME_ONLY=true
	shift
fi

if [ $# -ne 1 ]; then
	echo "Usage: $0 [--name] <id>   (1H to 7H; only 1H is pinned)" >&2
	exit 1
fi

MOREX_ASM="GCF_904849725.1_MorexV3_pseudomolecules_assembly"
GFF_MD5="f36efd457c5ad00bc6294bba16f364af"
GFF_URL="https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/904/849/725/$MOREX_ASM"
EFETCH="https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
ID="$1"

if ! [[ "$ID" =~ ^[1-7]H$ ]]; then
	echo "$0: invalid chromosome '$ID' (1H to 7H)" >&2
	exit 1
fi
if [ "$ID" != 1H ]; then
	echo "$0: only chromosome 1H is pinned" >&2
	exit 1
fi
LINES=("${LINES_1H[@]}")
N=${#LINES[@]}
if [ -n "${BARLEY_SHARDS:-}" ] && { ! [[ "$BARLEY_SHARDS" =~ ^[1-9][0-9]*$ ]] || [ "$BARLEY_SHARDS" -gt "$N" ]; }; then
	echo "$0: BARLEY_SHARDS must be an integer from 1 to $N, not '$BARLEY_SHARDS'" >&2
	exit 1
fi
GRAPH="barley_chr${ID}_k31_f1"
if $NAME_ONLY; then
	echo "$GRAPH"
	exit 0
fi

DEST="${VIZITIG_DIR:-$HOME/.vizitig}"
LOG="$DEST/data/.$GRAPH.log"
if [ -e "$DEST/data/$GRAPH.db" ] || [ -e "$DEST/index/$GRAPH" ]; then
	echo "$0: $GRAPH already exists in $DEST" >&2
	exit 1
fi

WORKDIR="$(mktemp -d)"
DATA="$WORKDIR/data"
GFF="$DATA/${MOREX_ASM}_genomic.gff.gz"
STARTED="$(date '+%Y-%m-%d %H:%M:%S %Z')"
STEP="download"
TIMES=""
exec 2> >(tee "${WORKDIR:?}/stderr" >&2)

# Writes $LOG: the run, the time of each step done, and the error if it failed.
finish() {
	local status=$?
	exec 2>&-
	mkdir -p "$DEST/data"
	{
		echo "Command:             $(basename "$0") $ID"
		echo "Started:             $STARTED"
		echo "Cores:               $(sysctl -n hw.ncpu 2> /dev/null || nproc)"
		printf '%s' "$TIMES"
		if [ $status -eq 0 ]; then
			echo "Finished:            $(date '+%Y-%m-%d %H:%M:%S %Z')"
		else
			sleep 1
			echo "Failed during $STEP (exit code $status):"
			tail -n 20 "$WORKDIR/stderr"
		fi
	} > "${LOG:?}"
	rm -rf "${WORKDIR:?}"
}
trap finish EXIT

# Downloads $2/$(basename $1) to $1, unless $1 exists.
fetch() {
	if [ ! -e "$1" ]; then
		echo "Downloading $(basename "$1")..."
		aria2c -x 8 -s 8 -k 20M --file-allocation=none --allow-overwrite=true --auto-file-renaming=false \
			--max-tries=20 --retry-wait=10 \
			--console-log-level=warn --summary-interval=0 \
			-d "$(dirname "$1")" -o "$(basename "$1").part" "$2/$(basename "$1")"
		mv "${1:?}.part" "${1:?}"
	fi
}

# Downloads the FASTA of the sequence $2 from E-utilities to $1, gzipped, unless $1 exists.
fetch_sequence() {
	if [ ! -e "$1" ]; then
		echo "Downloading $2..."
		curl -fsS --retry 20 --retry-all-errors --retry-delay 10 -o "${1:?}.fa.part" \
			"$EFETCH?db=nuccore&id=$2&rettype=fasta&retmode=text"
		gzip -n -c "${1:?}.fa.part" > "${1:?}.part"
		rm -f "${1:?}.fa.part"
		mv "${1:?}.part" "${1:?}"
	fi
}

# Prints $1 seconds as minutes and seconds.
duration() {
	printf '%dm %02ds' $(($1 / 60)) $(($1 % 60))
}

# Appends to $TIMES the time since $START, labelled $1, followed by $2 if given.
record() {
	TIMES+="$(printf '%-21s%s%s' "$1:" "$(duration $((SECONDS - START)))" "${2:+ $2}")"$'\n'
}

# MD5 of standard input.
stream_md5() {
	if command -v md5sum > /dev/null; then
		md5sum | cut -d' ' -f1
	else
		md5 -q
	fi
}

# MD5 of $1 currently published at $GFF_URL.
published_md5() {
	curl -fsS "$GFF_URL/md5checksums.txt" | awk -v f="./$(basename "$1")" '$2 == f { print $1 }'
}

# Appends to $CHECKS the MD5s of the GFF $1 (local, pinned $GFF_MD5, published); exits if they differ.
verify_gff() {
	local got published
	echo "Checking $(basename "$1")..."
	got="$(stream_md5 < "$1")"
	published="$(published_md5 "$1")" || published=""
	CHECKS+="  $(basename "$1")"$'\n'"    local $got, pinned $GFF_MD5, published ${published:-unavailable}"$'\n'
	if [ "$got" != "$GFF_MD5" ] || { [ -n "$published" ] && [ "$got" != "$published" ]; }; then
		printf '%s' "$CHECKS" >&2
		echo "$0: MD5 mismatch for $(basename "$1")" >&2
		exit 1
	fi
}

# Appends to $CHECKS the records, length and MD5 of the FASTA $1, decompressed
# from $4 (local, pinned: one record of $2 bp, MD5 $3); exits if they differ.
verify_fasta() {
	local got_records got_md5
	echo "Checking $(basename "$4")..."
	got_records="$(awk '/^>/ { r++; next } { n += length($0) } END { print r + 0, n + 0 }' "$1")"
	got_md5="$(stream_md5 < "$1")"
	CHECKS+="  $(basename "$4")"$'\n'"    records and bp $got_records, pinned 1 $2; MD5 $got_md5, pinned $3"$'\n'
	if [ "$got_records" != "1 $2" ] || [ "$got_md5" != "$3" ]; then
		printf '%s' "$CHECKS" >&2
		echo "$0: $(basename "$4") differs from its pins" >&2
		exit 1
	fi
}

mkdir -p "$DATA"
START=$SECONDS
fetch "$GFF" "$GFF_URL"
for line in "${LINES[@]}"; do
	read -r colour asm acc len md5 <<< "$line"
	fetch_sequence "$DATA/${colour}_chr$ID.fa.gz" "$acc"
done
record Download

STEP="checks"
START=$SECONDS
CHECKS=""
verify_gff "$GFF"
record Checks

# Every line in co_assemble/ for GGCAT, and in the manifest that colours it.
STEP="preparation"
START=$SECONDS
mkdir -p "$WORKDIR/in/co_assemble"
: > "${WORKDIR:?}/manifest.tsv"
for line in "${LINES[@]}"; do
	read -r colour asm acc len md5 <<< "$line"
	gzip -cd "$DATA/${colour}_chr$ID.fa.gz" > "${WORKDIR:?}/in/co_assemble/${colour:?}.fa"
	verify_fasta "$WORKDIR/in/co_assemble/$colour.fa" "$len" "$md5" "$DATA/${colour}_chr$ID.fa.gz"
	printf '%s\t%s\n' "$WORKDIR/in/co_assemble/$colour.fa" "$colour" >> "${WORKDIR:?}/manifest.tsv"
done
read -r MOREX _ MOREX_ACC _ <<< "${LINES[0]}"
CHR_GFF="$WORKDIR/$MOREX.gff"
gzip -cd "$GFF" | awk -F'\t' -v acc="$MOREX_ACC" '$1 == acc' > "${CHR_GFF:?}"
if [ ! -s "$CHR_GFF" ]; then
	echo "$0: no line of $(basename "$GFF") is on $MOREX_ACC" >&2
	exit 1
fi
record Preparation

# Built, coloured and annotated in $WORKDIR/vizitig, then moved to $DEST.
export VIZITIG_DIR="$WORKDIR/vizitig"
mkdir -p "$VIZITIG_DIR"
STEP="build"
START=$SECONDS
"$VIZITIG" create "$WORKDIR/in" -k 31 -f 1 -n uncoloured --edge-annotation
record Build

STEP="colouring"
START=$SECONDS
SHARDS=$(sysctl -n hw.ncpu 2> /dev/null || nproc)
SHARDS=$((SHARDS < N ? SHARDS : N))
# each shard holds a copy of the uncoloured graph: 19 is what granite's local SSD holds
SHARDS=$((SHARDS < 19 ? SHARDS : 19))
if [ -n "${BARLEY_SHARDS:-}" ]; then
	SHARDS=$BARLEY_SHARDS
fi
(cd "$CODE_DIR" && "$VENV_PYTHON" -m utils.shard_color uncoloured --manifest "$WORKDIR/manifest.tsv" \
	--shards "$SHARDS" --workdir "$WORKDIR/shards" --out "$GRAPH")
SPLIT="$("$VENV_PYTHON" -c '
import json, sys
t = json.load(open(sys.argv[1]))
print(", ".join(f"{name} {int(t[k]) // 60}m {int(t[k]) % 60:02d}s" for name, k in
                [("colour", "colour_s"), ("register", "register_s"), ("copy", "copy_rows_s"), ("index", "index_s")]))
' "$WORKDIR/shards/timings.json")" || SPLIT="phase times unavailable"
rm -rf "${WORKDIR:?}/shards"
record Colouring "($SHARDS shards: $SPLIT)"

STEP="annotation"
START=$SECONDS
"$VIZITIG" annotate "$GRAPH" --genome "$WORKDIR/in/co_assemble/$MOREX.fa" --metadata "$CHR_GFF" \
	--select_only exon
record Annotation

STEP="compaction"
START=$SECONDS
if compact_graph "$GRAPH"; then
	record Compaction
else
	record "Compaction FAILED (kept uncompacted)"
fi

STEP="move into $DEST"
mkdir -p "$DEST/data" "$DEST/index"
mv "${VIZITIG_DIR:?}/index/${GRAPH:?}" "${DEST:?}/index/"
mv "${VIZITIG_DIR:?}/data/${GRAPH:?}.db" "${DEST:?}/data/"

echo -e "\033[0;32mSuccessfully created, coloured and annotated DBG '$GRAPH'.\033[0m"
printf '%s' "$TIMES"
