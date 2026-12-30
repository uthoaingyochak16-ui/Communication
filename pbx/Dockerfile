FROM alpine:3.23

ARG ASTERISK_VERSION=20.15.2-r1

RUN apk add --no-cache "asterisk=${ASTERISK_VERSION}" \
        "asterisk-sample-config=${ASTERISK_VERSION}" "asterisk-srtp=${ASTERISK_VERSION}" \
        "asterisk-sounds-en=${ASTERISK_VERSION}" "asterisk-sounds-moh=${ASTERISK_VERSION}" openssl curl jq \
    && mkdir -p /etc/asterisk/templates /run/asterisk /var/lib/asterisk/keys \
        /var/log/asterisk /var/spool/asterisk/qf/calls \
    && chown -R asterisk:asterisk /etc/asterisk /run/asterisk /var/lib/asterisk \
        /var/log/asterisk /var/spool/asterisk

COPY config/ /etc/asterisk/templates/
COPY entrypoint.sh /entrypoint.sh
COPY sync.sh /usr/local/bin/pbx-sync.sh

RUN sed -i 's/\r$//' /entrypoint.sh /usr/local/bin/pbx-sync.sh /etc/asterisk/templates/* \
    && chmod 0555 /entrypoint.sh /usr/local/bin/pbx-sync.sh \
    && chown -R asterisk:asterisk /etc/asterisk/templates

USER asterisk:asterisk
EXPOSE 8088/tcp 8089/tcp 5060/udp 5060/tcp 10000-10199/udp
ENTRYPOINT ["/entrypoint.sh"]
