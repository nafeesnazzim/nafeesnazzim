# Adding a certificate

`certificates.py` keeps the [certificates page](https://nafeesnazzim.github.io/nafeesnazzim/certificates/) up to date. Run it from the repository root.

```sh
pip install opencv-python-headless numpy pikepdf   # "pdf" also needs tesseract

# 1. Only for photos of paper: flatten and clean. Skip this if the certificate is already digital.
python3 tools/certificates.py clean photo.jpg page.png --corners 158,135 1516,141 1579,2126 61,2157

# 2. Searchable PDF for the private records
python3 tools/certificates.py pdf 2027-03-14-example-certificate.pdf page.png

# 3. Add it to the page
python3 tools/certificates.py add page.png --section cyber --slug 2027-03-14-example-certificate \
  --title "Example Certificate" --issuer "Example Issuer" --date "14 March 2027" --result "Passed"

# 4. Confirm that everything agrees
python3 tools/certificates.py check
```

- **Sections:** `cyber`, `university`, `academic`, `languages`, `islamic`, `activities`
- **Order:** newest first, from the date at the start of the slug. The newest `cyber` entry hangs large, under the picture light.
- **`--place 1st`**, `2nd` or `3rd` adds a gold, silver or bronze seal. **`--colour`** suits certificates with a full-colour background. **`--turn cw`** or **`ccw`** makes a sideways page upright.
- **`--cover x0,y0,x1,y1`** hides a private number, such as a student reference, on the web copy.
- **Never add** identity documents, medical records, exam results, transcripts or marks sheets. This repository is public.

GitHub Pages publishes `docs/` from `main`, so the page updates a minute or so after a merge.
