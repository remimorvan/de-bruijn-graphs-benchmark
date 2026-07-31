CIC_GRAPH           := cic_k31_f1
CHR21_GRAPH         := chr21_k31_f1
CHR21_BOUNDED_GRAPH := chr21_k31_f1_reach0d20
GRAPHS              := $(CIC_GRAPH) $(CHR21_GRAPH) $(CHR21_BOUNDED_GRAPH)

DB_DIR      := dbs
RESULTS_DIR := results

.PHONY: clean graphs dbs

clean:
	rm -rf $(DB_DIR) $(RESULTS_DIR)
	for g in $(GRAPHS); do vizitig rm "$$g" || true; done

graphs:
	./create_dbs/build_dbg_cic.sh
	./create_dbs/build_dbg_chr21.sh
	./create_dbs/restrict_dbg_reachability.sh $(CHR21_GRAPH) 0 20

dbs:
	./create_dbs/create_all.sh $(CIC_GRAPH) $(DB_DIR)
	./create_dbs/create_all.sh $(CHR21_GRAPH) $(DB_DIR)
	./create_dbs/create_all.sh $(CHR21_BOUNDED_GRAPH) $(DB_DIR)
