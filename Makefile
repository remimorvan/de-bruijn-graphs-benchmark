CIC_GRAPH           := cic_k31_f1
GRAPHS              := $(CIC_GRAPH)

.PHONY: graphs dbs

graphs:
	./build_graphs/build_cic.sh

dbs:
	./export_dbs/export_all.sh $(CIC_GRAPH)
