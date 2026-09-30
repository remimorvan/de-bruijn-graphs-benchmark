MAIN := main-benchmark-dbg-graph-queries
# figures: figs/src/<name>.tex, compiled to figs/<name>.pdf
FIGS := $(patsubst figs/src/%.tex,figs/%.pdf,$(filter-out figs/src/preamble.tex,$(wildcard figs/src/*.tex)))

.PHONY: all paper figs clean

all: figs paper

paper:
	latexmk -pdf $(MAIN).tex

figs: $(FIGS)

figs/%.pdf: figs/src/%.tex figs/src/preamble.tex header/tikz.tex header/palette.tex
	cd figs/src && latexmk -pdf $*.tex
	cp figs/src/$*.pdf $@

clean:
	latexmk -c $(MAIN).tex
	cd figs/src && latexmk -C
