# String Search Server Installation Guide

## Prerequisites

- Python 3.8 or higher
- OpenSSL (for SSL certificate generation)
- Linux system with systemd
- UV package manager (recommended) or pip

## Installation Steps

1. Create a dedicated user and group:
```bash
sudo useradd -r -s /bin/false string-search
```

2. Create the installation directory:
```bash
sudo mkdir -p /opt/string-search
sudo chown string-search:string-search /opt/string-search
```

3. Copy project files:
```bash
sudo cp -r src/ config/ requirements.txt /opt/string-search/
```

4. Set up a Python virtual environment:
```bash
cd /opt/string-search
sudo python3 -m venv venv
sudo ./venv/bin/uv pip install -r requirements.txt
```

5. SSL Configuration (Required for Secure Operation):
```bash
# Create SSL directory with proper permissions
cd /opt/string-search/config
sudo mkdir -p ssl
sudo chown string-search:string-search ssl
cd ssl

# Generate a self-signed certificate (For production: Replace with proper SSL certificates)
sudo openssl req -x509 -newkey rsa:2048 \
    -keyout server.key \
    -out server.crt \
    -days 365 \
    -nodes \
    -subj '/CN=your.server.domain'

# Set secure permissions
sudo chown string-search:string-search server.key server.crt
sudo chmod 600 server.key
sudo chmod 644 server.crt
```

6. Configure the server:
Create /opt/string-search/config/server.conf with your settings:
```ini
[search]
# Path to your search file
file_path=/path/to/your/search/file.txt

# Whether to re-read the file on every query (affects performance)
reread_on_query=false

[server]
host=localhost
port=44445

[security]
# Enable SSL for secure communication (recommended for production)
ssl_enabled=true
cert_path=/opt/string-search/config/ssl/server.crt
key_path=/opt/string-search/config/ssl/server.key
```

7. Install the systemd service:
```bash
sudo cp config/string-search.service /etc/systemd/system/
sudo systemctl daemon-reload
```

8. Start and enable the service:
```bash
sudo systemctl start string-search
sudo systemctl enable string-search
```

## Security Configuration

1. SSL Authentication:
   - SSL is configured in server.conf using ssl_enabled=true/false
   - Default certificate location: /opt/string-search/config/ssl/
   - For production:
     - Replace self-signed certificates with trusted ones
     - Use a proper certificate chain
     - Implement regular certificate rotation
   - Client must use matching SSL configuration

2. File Permissions:
   - server.key: 600 (rw-------)
   - server.crt: 644 (rw-r--r--)
   - server.conf: 640 (rw-r-----)
   - All files should be owned by the string-search user

3. Network Security:
   - Default port: 44445
   - Configure your firewall to restrict access
   - Monitor for unauthorized access attempts

## Verifying Installation

1. Check service status:
```bash
sudo systemctl status string-search
```

2. View logs:
```bash
sudo journalctl -u string-search -f
```

3. Test with the provided client:
```bash
# Without SSL
python3 src/client.py --query "test string" --ssl false

# With SSL
python3 src/client.py --query "test string" --ssl true
```

## Monitoring and Maintenance

1. Log Rotation:
   - Logs are handled by systemd
   - Configure logrotate if needed for long-term storage

2. Performance Monitoring:
   - Watch memory usage with cached mode
   - Monitor response times
   - Check system resources regularly

3. Certificate Management:
   - Track certificate expiration dates
   - Plan renewal before expiry
   - Keep private keys secure

## Troubleshooting

1. Service fails to start:
   - Check logs: `sudo journalctl -u string-search -e`
   - Verify file permissions
   - Ensure ports are available

2. SSL Issues:
   - Verify certificate paths
   - Check certificate permissions
   - Validate certificate dates
   - Test with openssl: `openssl s_client -connect localhost:44445`

3. Performance problems:
   - Check reread_on_query setting
   - Monitor system resources
   - Verify file permissions and access times

## Support

For issues, consult:
1. Project documentation
2. System logs
3. Performance reports
4. Benchmark results

When reporting bugs, please include:
- Server version
- Configuration details
- Error messages
- System information
