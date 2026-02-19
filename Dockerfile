FROM python:latest
LABEL authors="Adam Culbertson"

RUN mkdir /server
WORKDIR /server
ADD japanese.py main.py requirements.txt ./japanese/
RUN pip install -r /server/japanese/requirements.txt && useradd -r -u 1001 server
EXPOSE 8080/tcp

USER server
ENTRYPOINT ["python", "/server/japanese/main.py"]
