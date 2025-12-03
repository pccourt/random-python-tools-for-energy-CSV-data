#!/usr/bin/env python3
"""
CSV DateTime Converter

This script processes a CSV file and adds datetime conversion columns.
Supports three input formats:
1. DATE (MM/DD/YYYY or YYYY-MM-DD) and TIME (HH:MM) columns
2. ts_start column with ISO 8601 format (e.g., 2025-06-01T04:15:00Z)
3. Existing YYYYMMDDHHMMSS column (just applies UTC offset)

Output includes:
- YYYYDDMMHHMMSS: Combined datetime with UTC offset applied
- Interval: Time difference in minutes from previous row

Usage: 
  python3 csv_datetime_converter.py input.csv output.csv [--utc-offset HOURS]

Examples:
  python3 csv_datetime_converter.py data.csv output.csv --utc-offset 5
  python3 csv_datetime_converter.py data.csv output.csv --utc-offset 0
"""

import csv
import sys
import argparse
from datetime import datetime, timedelta

def detect_date_format(date_str):
    """
    Detect the date format of a date string.
    
    Args:
        date_str: Date string to analyze
    
    Returns:
        Format string for datetime.strptime, or None if format not recognized
    """
    # Try MM/DD/YYYY format first
    try:
        datetime.strptime(date_str, '%m/%d/%Y')
        return '%m/%d/%Y'
    except ValueError:
        pass
    
    # Try YYYY-MM-DD format
    try:
        datetime.strptime(date_str, '%Y-%m-%d')
        return '%Y-%m-%d'
    except ValueError:
        pass
    
    return None

def convert_iso_datetime(iso_str, utc_offset_hours=5):
    """
    Convert ISO 8601 datetime string to YYYYDDMMHHMMSS format with UTC offset.
    
    Args:
        iso_str: ISO 8601 datetime string (e.g., "2025-06-01T04:15:00Z")
        utc_offset_hours: Hours to add to convert to UTC (default: +5 for EST to UTC)
    
    Returns:
        String in YYYYDDMMHHMMSS format
    """
    try:
        # Parse ISO 8601 format (handles both with and without 'Z' suffix)
        if iso_str.endswith('Z'):
            iso_str = iso_str[:-1] + '+00:00'
        
        # Parse the ISO datetime
        dt = datetime.fromisoformat(iso_str)
        
        # Apply UTC offset
        utc_datetime = dt + timedelta(hours=utc_offset_hours)
        
        # Format as YYYYDDMMHHMMSS
        return utc_datetime.strftime('%Y%m%d%H%M%S')
    except ValueError as e:
        print(f"Error parsing ISO datetime: {iso_str} - {e}", file=sys.stderr)
        return ""

def convert_datetime(date_str, time_str, utc_offset_hours=5):
    """
    Convert date and time strings to YYYYDDMMHHMMSS format with UTC offset.
    Automatically detects date format (MM/DD/YYYY or YYYY-MM-DD).
    
    Args:
        date_str: Date string in MM/DD/YYYY or YYYY-MM-DD format
        time_str: Time string in HH:MM format (24-hour)
        utc_offset_hours: Hours to add to convert to UTC (default: +5 for EST to UTC)
    
    Returns:
        String in YYYYDDMMHHMMSS format
    """
    try:
        # Detect date format
        date_format = detect_date_format(date_str)
        if date_format is None:
            print(f"Error: Unrecognized date format: {date_str}", file=sys.stderr)
            return ""
        
        # Parse the date and time
        date_obj = datetime.strptime(date_str, date_format)
        time_obj = datetime.strptime(time_str, '%H:%M')
        
        # Combine date and time
        combined = datetime.combine(date_obj.date(), time_obj.time())
        
        # Apply UTC offset
        utc_datetime = combined + timedelta(hours=utc_offset_hours)
        
        # Format as YYYYDDMMHHMMSS
        return utc_datetime.strftime('%Y%m%d%H%M%S')
    except ValueError as e:
        print(f"Error parsing date/time: {date_str}, {time_str} - {e}", file=sys.stderr)
        return ""

def convert_existing_datetime(datetime_str, utc_offset_hours=5):
    """
    Convert existing YYYYMMDDHHMMSS format string with UTC offset.
    
    Args:
        datetime_str: Existing datetime string in YYYYMMDDHHMMSS format
        utc_offset_hours: Hours to add to convert to UTC (default: +5 for EST to UTC)
    
    Returns:
        String in YYYYDDMMHHMMSS format with UTC offset applied
    """
    try:
        if not datetime_str or datetime_str.strip() == "":
            return ""
        
        # Parse the existing datetime string
        dt = datetime.strptime(datetime_str.strip(), '%Y%m%d%H%M%S')
        
        # Apply UTC offset
        utc_datetime = dt + timedelta(hours=utc_offset_hours)
        
        # Format as YYYYDDMMHHMMSS
        return utc_datetime.strftime('%Y%m%d%H%M%S')
    except ValueError as e:
        print(f"Error parsing existing datetime: {datetime_str} - {e}", file=sys.stderr)
        return ""

def calculate_interval(prev_datetime_str, curr_datetime_str):
    """
    Calculate the interval between two datetime strings in YYYYDDMMHHMMSS format.
    
    Args:
        prev_datetime_str: Previous row's datetime string
        curr_datetime_str: Current row's datetime string
    
    Returns:
        Interval in minutes as string, or empty string if calculation fails
    """
    try:
        if not prev_datetime_str or not curr_datetime_str:
            return ""
        
        # Parse the datetime strings
        prev_dt = datetime.strptime(prev_datetime_str, '%Y%m%d%H%M%S')
        curr_dt = datetime.strptime(curr_datetime_str, '%Y%m%d%H%M%S')
        
        # Calculate the difference in seconds
        interval_seconds = int((curr_dt - prev_dt).total_seconds())
        
        return str(int(interval_seconds/60))
    except ValueError as e:
        print(f"Error calculating interval: {prev_datetime_str}, {curr_datetime_str} - {e}", file=sys.stderr)
        return ""

def process_csv(input_file, output_file, utc_offset_hours=5):
    """
    Process the CSV file and add the new datetime column.
    Supports both DATE/TIME columns and ts_start ISO 8601 column.
    
    Args:
        input_file: Path to input CSV file
        output_file: Path to output CSV file
        utc_offset_hours: Hours to add to convert to UTC (default: +5 for EST to UTC)
    """
    try:
        with open(input_file, 'r', newline='', encoding='utf-8') as infile:
            reader = csv.DictReader(infile, skipinitialspace=True)
            
            # Determine which datetime columns are available
            has_date_time = 'DATE' in reader.fieldnames and 'TIME' in reader.fieldnames
            has_ts_start = 'ts_start' in reader.fieldnames
            has_existing_datetime = 'YYYYMMDDHHMMSS' in reader.fieldnames
            
            if not has_date_time and not has_ts_start and not has_existing_datetime:
                print("Error: CSV must contain either 'DATE' and 'TIME' columns, 'ts_start' column, or 'YYYYMMDDHHMMSS' column", file=sys.stderr)
                sys.exit(1)
            
            # Determine which conversion method to use
            if has_existing_datetime and not has_date_time and not has_ts_start:
                # Only YYYYMMDDHHMMSS column exists - just apply UTC offset
                conversion_mode = 'existing_datetime'
            elif has_ts_start and not has_date_time:
                # Only ts_start column exists
                conversion_mode = 'ts_start'
            elif has_date_time and not has_ts_start:
                # Only DATE/TIME columns exist
                conversion_mode = 'date_time'
            else:
                # Multiple options available - prioritize ts_start > existing_datetime > date_time
                if has_ts_start:
                    conversion_mode = 'ts_start'
                    print("Warning: Found multiple datetime columns. Using ts_start for conversion.", file=sys.stderr)
                elif has_existing_datetime:
                    conversion_mode = 'existing_datetime'
                    print("Warning: Found multiple datetime columns. Using existing YYYYMMDDHHMMSS for conversion.", file=sys.stderr)
                else:
                    conversion_mode = 'date_time'
            
            # Prepare output fieldnames - filter out any None values
            output_fieldnames = [f for f in reader.fieldnames if f is not None]
            
            # Check if YYYYDDMMHHMMSS column already exists
            if 'YYYYDDMMHHMMSS' not in output_fieldnames:
                output_fieldnames.append('YYYYDDMMHHMMSS')
            
            # Check if Interval column already exists
            if 'Interval' not in output_fieldnames:
                output_fieldnames.append('Interval')
            
            with open(output_file, 'w', newline='', encoding='utf-8') as outfile:
                writer = csv.DictWriter(outfile, fieldnames=output_fieldnames)
                writer.writeheader()
                
                rows_data = []
                for row in reader:
                    # Convert datetime with UTC offset based on conversion mode
                    if conversion_mode == 'ts_start':
                        datetime_str = convert_iso_datetime(row['ts_start'], utc_offset_hours)
                    elif conversion_mode == 'existing_datetime':
                        datetime_str = convert_existing_datetime(row['YYYYMMDDHHMMSS'], utc_offset_hours)
                    else:  # date_time mode
                        datetime_str = convert_datetime(row['DATE'], row['TIME'], utc_offset_hours)
                    
                    # Update or add the YYYYDDMMHHMMSS column
                    row['YYYYDDMMHHMMSS'] = datetime_str
                    
                    # Clean up any None keys that might have been introduced
                    if None in row:
                        row = {k: v for k, v in row.items() if k is not None}
                    
                    # Store row data for interval calculation
                    rows_data.append(row)
                
                # Calculate intervals
                for i, row in enumerate(rows_data):
                    if i == 0:
                        # First row: leave blank or use second row's interval
                        if len(rows_data) > 1:
                            # Use the interval from second row for first row
                            second_row_interval = calculate_interval(
                                rows_data[0]['YYYYDDMMHHMMSS'], 
                                rows_data[1]['YYYYDDMMHHMMSS']
                            )
                            row['Interval'] = second_row_interval
                        else:
                            row['Interval'] = ""
                    else:
                        # Calculate interval from previous row
                        interval = calculate_interval(
                            rows_data[i-1]['YYYYDDMMHHMMSS'], 
                            row['YYYYDDMMHHMMSS']
                        )
                        row['Interval'] = interval
                
                # Write all rows
                for row in rows_data:
                    writer.writerow(row)
        
        print(f"Successfully processed {input_file} and saved to {output_file}")
        print(f"Applied UTC offset: +{utc_offset_hours} hours")
        if conversion_mode == 'ts_start':
            print("Used ts_start column for datetime conversion")
        elif conversion_mode == 'existing_datetime':
            print("Used existing YYYYMMDDHHMMSS column for datetime conversion")
        else:
            print("Used DATE and TIME columns for datetime conversion")
        
    except FileNotFoundError:
        print(f"Error: Input file '{input_file}' not found", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error processing file: {e}", file=sys.stderr)
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(
        description='Convert CSV with DATE/TIME columns or ts_start column to include YYYYDDMMHHMMSS column with UTC offset'
    )
    parser.add_argument('input_file', help='Input CSV file path')
    parser.add_argument('output_file', help='Output CSV file path')
    parser.add_argument('--utc-offset', type=int, default=5, 
                       help='Hours to add to convert to UTC (default: +5 for EST to UTC). Use 0 to keep original timezone.')
    
    args = parser.parse_args()
    
    process_csv(args.input_file, args.output_file, args.utc_offset)

if __name__ == '__main__':
    main()
