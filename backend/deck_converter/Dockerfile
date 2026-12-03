# The deck converter: a Lambda container image (arm64) with LibreOffice Impress and poppler. It is the ONLY place an untrusted deck is opened.
# Debian + the Lambda runtime interface client (the Amazon Linux base images carry no LibreOffice). Fonts: Carlito and Caladea are metric-compatible with
# Calibri and Cambria, Liberation with Arial/Times/Courier, so line breaks match what the author saw. R401 adds the common free web fonts (Open Sans, Roboto, Lato,
# Montserrat, Inter, Poppins; OFL or Apache only, see fonts/NOTICE) and fontconfig aliases for names we cannot ship (Aptos, Segoe UI, Gotham, Euclid ...).
# Image growth budget: 120 MB (test_image.sh measures it).
FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
      libreoffice-impress libreoffice-draw fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation fonts-dejavu-core fonts-noto-core fonts-noto-cjk fonts-noto-color-emoji poppler-utils \
      fonts-open-sans fonts-roboto fonts-lato fonts-inter fontconfig \
    && mkdir -p /usr/share/licenses/fonts \
    && for d in /usr/share/doc/fonts-*; do mkdir -p /usr/share/licenses/fonts/$(basename $d) && cp -L $d/copyright /usr/share/licenses/fonts/$(basename $d)/ 2>/dev/null || true; done \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc /usr/share/man
COPY fonts/poppins/ /usr/share/fonts/truetype/poppins/
COPY fonts/montserrat/ /usr/share/fonts/truetype/montserrat/
COPY fonts/NOTICE /usr/share/licenses/fonts/NOTICE
COPY fonts/30-videomk-deck.conf /etc/fonts/conf.d/30-videomk-deck.conf
RUN fc-cache -f
RUN pip install --no-cache-dir awslambdaric==2.2.1 boto3 python-pptx defusedxml Pillow
ENV HOME=/tmp LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
WORKDIR /var/task
COPY deck_safe.py deck_extract.py doc_extract.py deck_timing.py deck_fidelity.py deck_render.py app.py ./
ENTRYPOINT ["/usr/local/bin/python", "-m", "awslambdaric"]
CMD ["app.handler"]
