import hashlib
import json
import os
import platform
import subprocess
import xml.etree.ElementTree as ET
import zipfile

import msoffcrypto
import openpyxl
from oletools.olevba import VBA_Parser
from openpyxl.utils.exceptions import InvalidFileException


def is_password_protected(file_path):
    """
    Checks if a Microsoft Office file is encrypted with a password.
    
    Args:
        file_path (str): The absolute or relative path to the file.
        
    Returns:
        bool: True if the file is password protected, False otherwise.
        
    Raises:
        ValueError: If the file format is completely invalid.
        RuntimeError: If the file cannot be securely inspected (e.g., exclusive locks).
    """
    try:
        with open(file_path, "rb") as f:
            office_file = msoffcrypto.OfficeFile(f)
            if office_file.is_encrypted():
                return True
    except msoffcrypto.exceptions.InvalidFileException:
        raise ValueError("Malformed or unsupported file format.")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"InspectionError: Cannot securely inspect file: {e!s}")
    return False

def analyze_workbook_structure(file_path, run_id):
    """
    Parses the workbook's underlying XML to determine sheet names, IDs, and visibility state.
    
    Args:
        file_path (str): Path to the Excel workbook.
        run_id (str): Unique execution identifier to prevent file overwrites.
        
    Returns:
        list: A list containing the path to the generated structural JSON file.
        
    Raises:
        ValueError: If the file is not a valid zip archive or contains malformed XML.
        RuntimeError: If an unexpected error occurs during structure analysis.
    """
    base_name = os.path.basename(file_path)
    output_file = f"extracted_data_{run_id}_{base_name}.json"
    
    try:
        with zipfile.ZipFile(file_path, 'r') as archive:
            workbook_xml = archive.read('xl/workbook.xml')
            root = ET.fromstring(workbook_xml)
            ns = {'main': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            
            extracted_sheets = []
            for sheet in root.findall('.//main:sheet', ns):
                sheet_name = sheet.attrib.get('name')
                sheet_id = sheet.attrib.get('sheetId')
                state = sheet.attrib.get('state', 'visible') 
                extracted_sheets.append({"name": sheet_name, "id": sheet_id, "state": state})
                
            with open(output_file, "w") as json_file:
                json.dump(extracted_sheets, json_file, indent=4)
            return [output_file]
            
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ValueError(f"FileFormatError or Malformed workbook structure: {type(e).__name__} - {e!s}")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Unexpected error during structure analysis: {e!s}")

def extract_formulas(file_path, run_id):
    """
    Extracts all formulas from the given Excel workbook using a memory-safe read-only stream.
    
    Args:
        file_path (str): Path to the Excel workbook.
        run_id (str): Unique execution identifier.
        
    Returns:
        list: A list containing the path to the generated formulas JSON file.
        
    Raises:
        ValueError: If the file format is invalid for openpyxl parsing.
        RuntimeError: If formula extraction fails unexpectedly.
    """
    base_name = os.path.basename(file_path)
    output_file = f"extracted_formulas_{run_id}_{base_name}.json"
    
    try:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=False)
        all_formulas = []
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            sheet.reset_dimensions()
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.data_type == 'f' or (isinstance(cell.value, str) and cell.value.startswith('=')):
                        safe_formula_value = str(cell.value) if cell.value is not None else ""
                        all_formulas.append({
                            "sheet": sheet_name,
                            "cell_reference": cell.coordinate,
                            "formula": safe_formula_value
                        })
        wb.close()
        with open(output_file, "w") as json_file:
            json.dump(all_formulas, json_file, indent=4)
        return [output_file]
    except InvalidFileException as e:
        raise ValueError(f"FileFormatError in openpyxl: {e!s}")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Formula extraction failed: {e!s}")

def extract_vba_macros(file_path, run_id):
    """
    Extracts embedded VBA macros from the Office file and generates verifiable metadata.
    
    Args:
        file_path (str): Path to the Office file.
        run_id (str): Unique execution identifier.
        
    Returns:
        list: A list of file paths to the generated VBA text files and the metadata JSON.
        
    Raises:
        RuntimeError: If macro extraction explicitly fails.
    """
    generated_files = []
    metadata = []
    try:
        vba_parser = VBA_Parser(file_path)
        if vba_parser.detect_vba_macros():
            base_name = os.path.splitext(os.path.basename(file_path))[0]
            for index, (filename, stream_path, vba_filename, vba_code) in enumerate(vba_parser.extract_macros()):
                safe_name = "".join([c for c in vba_filename if c.isalpha() or c.isdigit()]).rstrip()
                output_file = f"vba_module_{run_id}_{base_name}_{index}_{safe_name}.txt"
                
                with open(output_file, "w", encoding="utf-8") as f:
                    f.write(vba_code)
                generated_files.append(output_file)
                
                code_bytes = vba_code.encode('utf-8', errors='replace')
                metadata.append({
                    "module_name": safe_name,
                    "sha256": hashlib.sha256(code_bytes).hexdigest(),
                    "line_count": vba_code.count('\n') + 1,
                    "file_reference": output_file
                })
            
            if metadata:
                meta_file = f"vba_metadata_{run_id}_{base_name}.json"
                with open(meta_file, "w") as json_file:
                    json.dump(metadata, json_file, indent=4)
                generated_files.append(meta_file)
                
        return generated_files
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"VBA macro extraction failed explicitly: {e!s}")

def extract_access_db(file_path, run_id):
    """
    Extracts table schemas from an MS Access database. 
    Uses mdbtools for Linux/Docker parity, with a pyodbc fallback for Windows local dev.
    
    Args:
        file_path (str): Path to the Access database (.accdb or .mdb).
        run_id (str): Unique execution identifier.
        
    Returns:
        list: A list containing the path to the extracted database JSON file.
        
    Raises:
        PermissionError: If the database is password protected.
        RuntimeError: If extraction times out, fails, or the file is exclusively locked.
        ValueError: If connection to the database fails for other reasons.
    """
    base_name = os.path.basename(file_path)
    output_file = f"extracted_access_data_{run_id}_{base_name}.json"
    
    if platform.system() != "Windows":
        try:
            tables_out = subprocess.run(["mdb-tables", "-1", str(file_path)], capture_output=True, text=True, check=True, timeout=60)
            tables = sorted([t for t in tables_out.stdout.splitlines() if len(t) > 0])
            extracted_tables = [{"table_name": t, "status": "Schema Extracted via mdbtools"} for t in tables]
            with open(output_file, "w") as json_file:
                json.dump(extracted_tables, json_file, indent=4)
            return [output_file]
        except subprocess.TimeoutExpired:
            raise RuntimeError("Access extraction timed out (Hung Process).")
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"mdbtools extraction failed in Linux environment: {e!s}")
            
    else:
        # Requires the Microsoft Access Database Engine Redistributable installed
        # on the Windows machine (provides the ODBC driver below). Not bundled
        # with pyodbc — download separately from Microsoft if "Driver not found"
        # errors occur: https://www.microsoft.com/en-us/download/details.aspx?id=54920
        import pyodbc
        conn_str = r'DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};DBQ=' + file_path + ';'
        try:
            conn = pyodbc.connect(conn_str)
            cursor = conn.cursor()
            tables = sorted([row.table_name for row in cursor.tables(tableType='TABLE')])
            extracted_tables = []
            for table in tables:
                cursor.execute(f"SELECT * FROM [{table}]")
                columns = [column[0] for column in cursor.description]
                extracted_tables.append({"table_name": table, "columns": columns, "status": "Schema Extracted via pyodbc (Local Win)"})
            conn.close()
            with open(output_file, "w") as json_file:
                json.dump(extracted_tables, json_file, indent=4)
            return [output_file]
        except pyodbc.Error as e:
            err_text = str(e.args[1]).lower() if len(e.args) > 1 else str(e).lower()
            
            if "password" in err_text or "not a valid password" in err_text:
                raise PermissionError("Access Database is password protected.")
            elif "exclusive" in err_text or "in use" in err_text:
                raise RuntimeError("Access Database is exclusively locked by another process.")
            raise ValueError(f"Database connection failed: {err_text}")
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"Access extraction failed: {e!s}")