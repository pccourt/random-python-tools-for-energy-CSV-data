#!/usr/bin/env python3
"""
SolarNetwork API Batch Data Collector

This script calls the SolarNetwork API multiple times with different date ranges
and appends all results to a single CSV file. Uses proper SolarNetwork V2 authentication
and handles rate limiting with exponential backoff.

Usage: python3 solarnetwork_api_batch.py token secret start_date end_date output_file.csv [options]
Example: python3 solarnetwork_api_batch.py efVZFP@)a!rIpkynnV#1 your_secret 2025-01-01 2025-12-31 output_data.csv --node-id 604 --source-ids "/MILT1/MILT1/MILT1/CON/1"
"""

import requests
import csv
import sys
import argparse
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
import time
import hmac
import hashlib
import urllib.parse

def get_x_sn_date(dt: datetime) -> str:
    """Format datetime to SolarNetwork date format."""
    return dt.strftime("%a, %d %b %Y %H:%M:%S GMT")

def uri_encode(s: str) -> str:
    """
    Custom URI encoding function as specified by SolarNetwork.
    Only A-Z, a-z, 0-9, _, -, ~, and . are kept, others are replaced with %XX.
    """
    result = ""
    for char in s:
        if char.isalnum() or char in "_-~.":
            result += char
        else:
            result += f"%{ord(char):02X}"
    return result

def trim(s: str) -> str:
    """Remove leading and trailing whitespace."""
    return s.strip()

def hex_encode(data: bytes) -> str:
    """Convert bytes to lowercase hexadecimal string."""
    return data.hex().lower()

def sha256(data: str) -> bytes:
    """SHA256 hash of string data."""
    return hashlib.sha256(data.encode('utf-8')).digest()

def hmac_sha256(key: bytes, data: str) -> bytes:
    """HMAC-SHA256 of data using key."""
    return hmac.new(key, data.encode('utf-8'), hashlib.sha256).digest()

def generate_signing_key(secret: str, dt: datetime) -> bytes:
    """Generate SolarNetwork signing key."""
    utc_date = dt.strftime("%Y%m%d")
    inner_key = hmac_sha256(f"SNWS2{secret}".encode('utf-8'), utc_date)
    return hmac_sha256(inner_key, "snws2_request")

def generate_canonical_query_parameters(params: dict) -> str:
    """Generate canonical query parameters string."""
    if not params:
        return ""
    
    # Sort parameters by key
    sorted_params = sorted(params.items())
    
    result_parts = []
    for key, value in sorted_params:
        encoded_key = uri_encode(str(key))
        encoded_value = uri_encode(str(value))
        result_parts.append(f"{encoded_key}={encoded_value}")
    
    return "&".join(result_parts)

def generate_canonical_headers(headers: dict) -> tuple[str, str]:
    """Generate canonical headers and signed header names."""
    # Filter and lowercase headers
    filtered_headers = {}
    for key, value in headers.items():
        if key.lower() in ['host', 'x-sn-date'] or key.lower().startswith('x-sn-'):
            filtered_headers[key.lower()] = trim(str(value))
    
    # Sort by header name
    sorted_headers = sorted(filtered_headers.items())
    
    # Generate canonical headers string
    canonical_headers = []
    for name, value in sorted_headers:
        canonical_headers.append(f"{name}:{value}")
    canonical_headers_str = "\n".join(canonical_headers)
    
    # Generate signed header names
    signed_header_names = ";".join([name for name, _ in sorted_headers])
    
    return canonical_headers_str, signed_header_names

def generate_canonical_request_message(
    method: str, 
    path: str, 
    query_params: dict, 
    headers: dict, 
    body: str
) -> str:
    """Generate canonical request message."""
    # HTTP verb
    http_verb = method.upper()
    
    # Canonical URI
    canonical_uri = path
    
    # Canonical query parameters
    canonical_query = generate_canonical_query_parameters(query_params)
    
    # Canonical headers and signed header names
    canonical_headers, signed_header_names = generate_canonical_headers(headers)
    
    # Body content SHA256 digest
    body_digest = hex_encode(sha256(body))
    
    # Combine all parts
    parts = [
        http_verb,
        canonical_uri,
        canonical_query,
        canonical_headers,
        signed_header_names,
        body_digest
    ]
    
    return "\n".join(parts)

def generate_signing_message(dt: datetime, canonical_request: str) -> str:
    """Generate signing message."""
    canonical_digest = hex_encode(sha256(canonical_request))
    timestamp = dt.strftime("%Y%m%dT%H%M%SZ")
    
    return f"SNWS2-HMAC-SHA256\n{timestamp}\n{canonical_digest}"

def generate_auth_header(
    token: str,
    secret: str,
    method: str,
    path: str,
    query_params: dict,
    headers: dict,
    body: str,
    dt: datetime,
) -> str:
    """Generate SolarNetwork V2 authentication header."""
    # Generate canonical request message
    canonical_request = generate_canonical_request_message(
        method, path, query_params, headers, body
    )
    
    # Generate signing key
    signing_key = generate_signing_key(secret, dt)
    
    # Generate signing message
    signing_message = generate_signing_message(dt, canonical_request)
    
    # Generate signature
    signature = hex_encode(hmac_sha256(signing_key, signing_message))
    
    # Generate signed header names
    _, signed_header_names = generate_canonical_headers(headers)
    
    # Build authorization header
    return f"SNWS2 Credential={token},SignedHeaders={signed_header_names},Signature={signature}"

def generate_date_ranges(start_date_str, end_date_str):
    """Generate monthly date ranges between start and end dates."""
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d')
    
    current_date = start_date.replace(day=1)
    
    while current_date <= end_date:
        next_month = current_date + relativedelta(months=1)
        month_end = min(next_month, end_date)
        
        yield current_date.strftime('%Y-%m-%d'), month_end.strftime('%Y-%m-%d')
        current_date = next_month

def call_solarnetwork_api_with_retry(local_start_date, local_end_date, token, secret, node_id, source_ids, max_retries=3):
    """Call the SolarNetwork API with retry logic for rate limiting."""
    for attempt in range(max_retries + 1):
        try:
            # Generate fresh timestamp for each call
            now = datetime.utcnow()
            date = get_x_sn_date(now)
            
            # API parameters
            query_params = {
                'nodeId': node_id,
                'sourceIds': source_ids,
                'withoutTotalResultsCount': 'true',
                'aggregation': 'FifteenMinute',
                'localStartDate': local_start_date,
                'localEndDate': local_end_date
            }
            
            # API path and headers
            path = "/solarquery/api/v1/sec/datum/stream/datum"
            headers = {
                "host": "data.solarnetwork.net",
                "x-sn-date": date
            }
            
            # Generate authentication header
            auth = generate_auth_header(
                token, secret, "GET", path, query_params, headers, "", now
            )
            
            # Prepare final headers
            final_headers = {
                "Accept": "text/csv",
                "host": "data.solarnetwork.net",
                "x-sn-date": date,
                "Authorization": auth
            }
            
            # Build URL
            query_string = generate_canonical_query_parameters(query_params)
            url = f"https://data.solarnetwork.net{path}?{query_string}"
            
            print(f"Fetching data for {local_start_date} to {local_end_date} (attempt {attempt + 1})...")
            response = requests.get(url, headers=final_headers, timeout=60)
            
            if response.status_code == 403:
                print(f"✗ Authentication failed for {local_start_date} to {local_end_date}")
                return None
            
            if response.status_code == 429:
                if attempt < max_retries:
                    # Rate limited - wait with exponential backoff
                    wait_time = (2 ** attempt) * 5  # 5, 10, 20 seconds
                    print(f"⚠ Rate limited. Waiting {wait_time} seconds before retry...")
                    time.sleep(wait_time)
                    continue
                else:
                    print(f"✗ Rate limited after {max_retries} retries for {local_start_date} to {local_end_date}")
                    return None
            
            response.raise_for_status()
            
            if 'Bad credentials' in response.text or 'success' in response.text:
                print(f"✗ API returned error for {local_start_date} to {local_end_date}: {response.text.strip()}")
                return None
            
            if response.text.strip():
                print(f"✓ Successfully fetched {len(response.text.splitlines())} lines")
                return response.text
            else:
                print(f"⚠ No data returned for {local_start_date} to {local_end_date}")
                print(f"   Response status: {response.status_code}")
                print(f"   Response content: {response.text[:200]}...")
                return None
                
        except requests.exceptions.RequestException as e:
            if attempt < max_retries:
                wait_time = (2 ** attempt) * 2  # 2, 4, 8 seconds
                print(f"⚠ Request error: {e}. Waiting {wait_time} seconds before retry...")
                time.sleep(wait_time)
                continue
            else:
                print(f"✗ Error fetching data for {local_start_date} to {local_end_date}: {e}")
                return None
    
    return None

def append_csv_data(csv_data, output_file, is_first_batch=False):
    """Append CSV data to the output file."""
    if not csv_data:
        return
    
    lines = csv_data.strip().split('\n')
    if not lines:
        return
    
    mode = 'w' if is_first_batch else 'a'
    
    with open(output_file, mode, newline='', encoding='utf-8') as f:
        if is_first_batch:
            f.write(csv_data)
            if not csv_data.endswith('\n'):
                f.write('\n')
        else:
            if len(lines) > 1:
                f.write('\n'.join(lines[1:]))
                if not csv_data.endswith('\n'):
                    f.write('\n')

def main():
    parser = argparse.ArgumentParser(
        description='Collect SolarNetwork API data for multiple months and save to CSV'
    )
    parser.add_argument('token', help='SolarNetwork API token')
    parser.add_argument('secret', help='SolarNetwork API secret')
    parser.add_argument('start_date', help='Start date in YYYY-MM-DD format')
    parser.add_argument('end_date', help='End date in YYYY-MM-DD format')
    parser.add_argument('output_file', help='Output CSV file path')
    parser.add_argument('--node-id', default='604', 
                       help='SolarNetwork node ID (default: 604)')
    parser.add_argument('--source-ids', default='/MILT1/MILT1/MILT1/CON/1',
                       help='SolarNetwork source IDs (default: /MILT1/MILT1/MILT1/CON/1)')
    parser.add_argument('--delay', type=float, default=1.0, 
                       help='Delay between API calls in seconds (default: 1.0)')
    parser.add_argument('--max-retries', type=int, default=3,
                       help='Maximum retries for rate limited requests (default: 3)')
    
    args = parser.parse_args()
    
    # Validate date formats
    try:
        datetime.strptime(args.start_date, '%Y-%m-%d')
        datetime.strptime(args.end_date, '%Y-%m-%d')
    except ValueError:
        print("Error: Dates must be in YYYY-MM-DD format")
        sys.exit(1)
    
    print(f"Starting data collection from {args.start_date} to {args.end_date}")
    print(f"Output file: {args.output_file}")
    print(f"Node ID: {args.node_id}")
    print(f"Source IDs: {args.source_ids}")
    print(f"API delay: {args.delay} seconds")
    print(f"Max retries: {args.max_retries}")
    print(f"Using token: {args.token[:10]}...")
    print("-" * 50)
    
    total_batches = 0
    successful_batches = 0
    is_first_batch = True
    
    try:
        for month_start, month_end in generate_date_ranges(args.start_date, args.end_date):
            total_batches += 1
            
            csv_data = call_solarnetwork_api_with_retry(
                month_start, month_end, args.token, args.secret, 
                args.node_id, args.source_ids, args.max_retries
            )
            
            if csv_data:
                append_csv_data(csv_data, args.output_file, is_first_batch)
                successful_batches += 1
                is_first_batch = False
            
            if total_batches < len(list(generate_date_ranges(args.start_date, args.end_date))):
                time.sleep(args.delay)
        
        print("-" * 50)
        print(f"Data collection complete!")
        print(f"Total months processed: {total_batches}")
        print(f"Successful batches: {successful_batches}")
        print(f"Failed batches: {total_batches - successful_batches}")
        print(f"Output saved to: {args.output_file}")
        
        if successful_batches < total_batches:
            print(f"\n⚠️  {total_batches - successful_batches} API calls failed.")
        
    except KeyboardInterrupt:
        print("\nData collection interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
