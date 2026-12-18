proxy_pass http://django;
proxy_http_version 1.1;
proxy_set_header Connection "";   # needed for upstream keepalive
proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
# overwritten, not appended: clients cannot spoof their address to dodge throttles
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_read_timeout 60s;
