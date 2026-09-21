CIC_GRAPH           := cic_k31_f1
CHR21_GRAPH         := chr21_k31_f1
CHR21_BOUNDED_GRAPH := chr21_k31_f1_reach0d20
GRAPHS              := $(CIC_GRAPH) $(CHR21_GRAPH) $(CHR21_BOUNDED_GRAPH)

.PHONY: graphs dbs

graphs:
	./build_graphs/build_cic.sh
	./build_graphs/build_chr21.sh
	./build_graphs/restrict_reachability.sh $(CHR21_GRAPH) 0 20

dbs:
	./export_dbs/export_all.sh $(CIC_GRAPH)
	./export_dbs/export_all.sh $(CHR21_GRAPH)
	./export_dbs/export_all.sh $(CHR21_BOUNDED_GRAPH)
