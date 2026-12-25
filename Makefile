.PHONY: spec test lint clean package publish

test: spec

spec:
	python3 -m pytest \
		-vv \
		-qq \
		--timeout=9 \
		--durations=10 \
		--cov podpointclient \
		--cov-report term \
		--cov-report html \
		-o console_output_style=count \
		-p no:sugar \
		-s \
		-vv \
		tests

lint:
	python3 -m pylint --disable=all --enable=E,unused-import podpointclient

clean:
	rm -rf dist/*

package:
	python3 -m build

publish: clean package
	twine upload dist/* --verbose
