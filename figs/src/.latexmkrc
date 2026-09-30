# bubble shapes of `\bubble` (header/tikz.tex), computed from the paths LaTeX records
add_cus_dep('bubdat', 'bubtex', 0, 'bubbles');
sub bubbles { return system("../../.venv/bin/python ../../tools/bubbles.py \"$_[0]\""); }
