PY ?= python3
SEL = $(if $(ONLY),--only $(ONLY)) $(if $(SKIP),--skip $(SKIP))

.PHONY: add remove status list test
add:
	$(PY) -m tts_enhance add $(SEL)
remove:
	$(PY) -m tts_enhance remove $(SEL)
status:
	$(PY) -m tts_enhance status $(SEL)
list:
	$(PY) -m tts_enhance list
test:
	$(PY) -m unittest discover -s tests -t . -v
