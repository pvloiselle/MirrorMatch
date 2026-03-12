import pandas as pd

def extract_excel_data(file_path: str):
    """
    Extracts structured data from all sheets in the Excel file.
    Returns a dictionary with sheet names as keys and a list of row dictionaries as values.
    """
    xls = pd.ExcelFile(file_path)
    data = {}

    for sheet in xls.sheet_names:
        df = xls.parse(sheet)
        df = df.fillna("").astype(str)
        data[sheet] = df.to_dict(orient="records")

    return data
