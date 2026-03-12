"""
Visualize PDF extraction layout to understand element positioning.
Generates an HTML file showing the page layout with all elements positioned
exactly as pdfplumber extracted them.
"""

import json
from typing import List, Dict, Any, Optional
from pathlib import Path

def create_page_visualization(elements: List[Any], pdf_path: str = None, _pos=None, _txt=None) -> str:
    """
    Create an HTML visualization of extracted elements.
    Shows elements with their actual x, y, width, height from pdfplumber.
    """
    
    if _pos is None:
        def _pos(el):
            raw_pos = None
            if isinstance(el, dict):
                raw_pos = el.get("position")
            else:
                raw_pos = getattr(el, "position", None)
            out = {}
            if isinstance(raw_pos, dict):
                for k in ("x", "y", "width", "height"):
                    v = raw_pos.get(k)
                    if v is not None:
                        try:
                            out[k] = float(v)
                        except:
                            pass
                return out
            for k in ("x", "y", "width", "height"):
                if hasattr(raw_pos, k):
                    try:
                        out[k] = float(getattr(raw_pos, k))
                    except:
                        pass
            return out
    
    if _txt is None:
        def _txt(el):
            return str(getattr(el, "content", "") or (el.get("content") if isinstance(el, dict) else "") or "")
    
    # Find page bounds
    max_x = 0
    max_y = 0
    for el in elements:
        pos = _pos(el)
        if pos.get("x") is not None and pos.get("width") is not None:
            max_x = max(max_x, pos["x"] + pos.get("width", 0))
        if pos.get("y") is not None and pos.get("height") is not None:
            max_y = max(max_y, pos["y"] + pos.get("height", 0))
    
    # Add padding
    max_x = max_x + 50
    max_y = max_y + 50
    
    # Scale for visualization (fit in viewport)
    scale = min(800 / max_x, 1000 / max_y) if max_x > 0 and max_y > 0 else 1
    
    # Categorize elements
    fund_elements = []
    column_elements = []
    percentile_elements = []
    date_elements = []
    other_elements = []
    
    for i, el in enumerate(elements):
        txt = _txt(el).strip()
        pos = _pos(el)
        
        if not txt or pos.get("x") is None:
            continue
        
        el_info = {
            "index": i,
            "text": txt,
            "x": pos.get("x", 0),
            "y": pos.get("y", 0),
            "width": pos.get("width", 0),
            "height": pos.get("height", 0),
            "element": el,
        }
        
        # Categorize
        if "fund" in txt.lower() or "(" in txt and ")" in txt:
            # Likely a fund element with rank
            fund_elements.append(el_info)
        elif "years" in txt.lower() and "return" in txt.lower():
            column_elements.append(el_info)
        elif txt.replace("th", "").strip().isdigit() or any(pct in txt for pct in ["5th", "10th", "15th", "20th", "25th", "30th", "35th", "40th", "45th", "50th", "55th", "60th", "65th", "70th", "75th", "80th", "85th", "90th", "95th", "100th"]):
            percentile_elements.append(el_info)
        elif any(month in txt for month in ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]):
            date_elements.append(el_info)
        else:
            other_elements.append(el_info)
    
    # Generate HTML
    html = f"""<!DOCTYPE html>
<html>
<head>
    <title>PDF Extraction Visualization</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            margin: 0;
            padding: 20px;
            background: #f0f0f0;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
        }}
        h1 {{
            color: #333;
        }}
        .info {{
            background: white;
            padding: 15px;
            margin-bottom: 20px;
            border-radius: 5px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .info p {{
            margin: 5px 0;
            font-size: 14px;
        }}
        .canvas-container {{
            background: white;
            padding: 20px;
            border-radius: 5px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            overflow-x: auto;
        }}
        svg {{
            border: 1px solid #ccc;
            background: white;
        }}
        .element {{
            cursor: pointer;
        }}
        .element:hover {{
            opacity: 0.7;
        }}
        .element-rect {{
            stroke: #333;
            stroke-width: 1;
            fill-opacity: 0.1;
        }}
        .fund-element .element-rect {{
            stroke: #e74c3c;
            fill: #e74c3c;
        }}
        .column-element .element-rect {{
            stroke: #3498db;
            fill: #3498db;
        }}
        .percentile-element .element-rect {{
            stroke: #27ae60;
            fill: #27ae60;
        }}
        .date-element .element-rect {{
            stroke: #f39c12;
            fill: #f39c12;
        }}
        .other-element .element-rect {{
            stroke: #95a5a6;
            fill: #95a5a6;
        }}
        .element-text {{
            font-size: 10px;
            pointer-events: none;
            overflow: hidden;
        }}
        .legend {{
            display: flex;
            gap: 20px;
            margin-bottom: 20px;
            flex-wrap: wrap;
        }}
        .legend-item {{
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 14px;
        }}
        .legend-color {{
            width: 20px;
            height: 20px;
            border-radius: 3px;
        }}
        .tooltip {{
            position: absolute;
            background: rgba(0,0,0,0.9);
            color: white;
            padding: 8px 12px;
            border-radius: 4px;
            font-size: 12px;
            pointer-events: none;
            z-index: 1000;
            max-width: 300px;
            word-wrap: break-word;
        }}
        .grid-analysis {{
            margin-top: 20px;
            background: white;
            padding: 15px;
            border-radius: 5px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .grid-analysis h3 {{
            margin-top: 0;
            color: #333;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 10px;
        }}
        th, td {{
            border: 1px solid #ddd;
            padding: 8px;
            text-align: left;
            font-size: 12px;
        }}
        th {{
            background: #ecf0f1;
            font-weight: bold;
        }}
        tr:nth-child(even) {{
            background: #f9f9f9;
        }}
        .badari {{
            background: #fff3cd;
            font-weight: bold;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>PDF Extraction Visualization</h1>
        
        <div class="info">
            <p><strong>Total elements:</strong> {len(elements)}</p>
            <p><strong>Page dimensions:</strong> {max_x:.1f} × {max_y:.1f} px</p>
            <p><strong>Scale:</strong> {scale:.2f}x</p>
            <p><strong>Fund elements:</strong> {len(fund_elements)} | 
               <strong>Column headers:</strong> {len(column_elements)} | 
               <strong>Percentile labels:</strong> {len(percentile_elements)}</p>
        </div>
        
        <div class="legend">
            <div class="legend-item">
                <div class="legend-color" style="background: rgba(231, 76, 60, 0.3); border: 2px solid #e74c3c;"></div>
                <span>Fund Elements</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: rgba(52, 152, 219, 0.3); border: 2px solid #3498db;"></div>
                <span>Column Headers</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: rgba(39, 174, 96, 0.3); border: 2px solid #27ae60;"></div>
                <span>Percentile Labels</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: rgba(243, 156, 18, 0.3); border: 2px solid #f39c12;"></div>
                <span>Date Elements</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: rgba(149, 165, 166, 0.3); border: 2px solid #95a5a6;"></div>
                <span>Other Elements</span>
            </div>
        </div>
        
        <div class="canvas-container">
            <svg width="{max_x * scale + 20}" height="{max_y * scale + 20}" id="canvas">
                <!-- Grid lines for reference -->
                <defs>
                    <pattern id="grid" width="100" height="100" patternUnits="userSpaceOnUse">
                        <path d="M 100 0 L 0 0 0 100" fill="none" stroke="#e0e0e0" stroke-width="0.5"/>
                    </pattern>
                </defs>
                <rect width="{max_x * scale + 20}" height="{max_y * scale + 20}" fill="url(#grid)" />
                
                <!-- Column header bounds (if any columns detected) -->
"""
    
    # Add column bounds visualization if columns exist
    if column_elements:
        col_positions = sorted([e["x"] for e in column_elements])
        html += "                <!-- Column bounds -->\n"
        for i, col_x in enumerate(col_positions):
            if i == 0:
                bound_min = col_x - 50
                bound_max = (col_positions[0] + col_positions[1]) / 2 if len(col_positions) > 1 else col_x + 100
            elif i == len(col_positions) - 1:
                bound_min = (col_positions[i-1] + col_x) / 2
                bound_max = col_x + 100
            else:
                bound_min = (col_positions[i-1] + col_x) / 2
                bound_max = (col_x + col_positions[i+1]) / 2
            
            html += f'                <rect x="{bound_min * scale + 10}" y="10" width="{(bound_max - bound_min) * scale}" height="{max_y * scale}" fill="none" stroke="#cccccc" stroke-width="2" stroke-dasharray="5,5" opacity="0.5"/>\n'
    
    # Add elements
    for el_info in fund_elements + column_elements + percentile_elements + date_elements + other_elements:
        x = el_info["x"] * scale + 10
        y = el_info["y"] * scale + 10
        w = el_info["width"] * scale
        h = el_info["height"] * scale
        text = el_info["text"][:80]  # Truncate for display
        
        # Determine class
        if el_info in fund_elements:
            cls = "fund-element"
        elif el_info in column_elements:
            cls = "column-element"
        elif el_info in percentile_elements:
            cls = "percentile-element"
        elif el_info in date_elements:
            cls = "date-element"
        else:
            cls = "other-element"
        
        # Special highlight for Badari
        extra_class = " badari" if "badari" in text.lower() else ""
        
        html += f'''                <g class="element {cls}" data-index="{el_info['index']}" data-text="{text}" title="{text}">
                    <rect class="element-rect" x="{x}" y="{y}" width="{w}" height="{h}" />
                    <text class="element-text" x="{x + 2}" y="{y + 10}" fill="black" font-weight="bold">{text}</text>
                </g>
'''
    
    html += """            </svg>
        </div>
        
        <div class="grid-analysis">
            <h3>Detailed Element List (Fund Elements)</h3>
            <table>
                <tr>
                    <th>Index</th>
                    <th>Text</th>
                    <th>X Position</th>
                    <th>Y Position</th>
                    <th>Width</th>
                    <th>Height</th>
                    <th>Notes</th>
                </tr>
"""
    
    for el_info in sorted(fund_elements, key=lambda e: e["y"]):
        text = el_info["text"][:100]
        badari_mark = " ⭐" if "badari" in text.lower() else ""
        row_class = 'class="badari"' if "badari" in text.lower() else ""
        
        # Determine which column this element falls into
        col_bounds = []
        if column_elements:
            col_positions = sorted([e["x"] for e in column_elements])
            for i, col_x in enumerate(col_positions):
                if i == 0:
                    bound_min = col_x - 50
                    bound_max = (col_positions[0] + col_positions[1]) / 2 if len(col_positions) > 1 else col_x + 100
                elif i == len(col_positions) - 1:
                    bound_min = (col_positions[i-1] + col_x) / 2
                    bound_max = col_x + 100
                else:
                    bound_min = (col_positions[i-1] + col_x) / 2
                    bound_max = (col_x + col_positions[i+1]) / 2
                
                col_bounds.append((col_positions[i], bound_min, bound_max, len(col_elements) > i and column_elements[i]["text"]))
        
        # Find which column this element falls into
        in_column = "OUT OF BOUNDS"
        for col_x, bound_min, bound_max, col_label in col_bounds:
            if bound_min <= el_info["x"] <= bound_max:
                in_column = col_label or f"Around x={col_x:.1f}"
                break
        
        html += f'''                <tr {row_class}>
                    <td>{el_info['index']}</td>
                    <td>{text}{badari_mark}</td>
                    <td>{el_info['x']:.1f}</td>
                    <td>{el_info['y']:.1f}</td>
                    <td>{el_info['width']:.1f}</td>
                    <td>{el_info['height']:.1f}</td>
                    <td>{in_column}</td>
                </tr>
'''
    
    html += """            </table>
        </div>
        
        <div class="grid-analysis">
            <h3>Column Headers Detected</h3>
            <table>
                <tr>
                    <th>Text</th>
                    <th>X Position</th>
                    <th>Y Position</th>
                    <th>Width</th>
                </tr>
"""
    
    for el_info in sorted(column_elements, key=lambda e: e["x"]):
        html += f'''                <tr>
                    <td>{el_info['text']}</td>
                    <td>{el_info['x']:.1f}</td>
                    <td>{el_info['y']:.1f}</td>
                    <td>{el_info['width']:.1f}</td>
                </tr>
'''
    
    html += """            </table>
        </div>
        
        <script>
            document.querySelectorAll('.element').forEach(el => {
                el.addEventListener('click', function(e) {
                    alert('Index: ' + this.dataset.index + '\\nText: ' + this.dataset.text);
                });
            });
        </script>
    </div>
</body>
</html>
"""
    
    return html


def visualize_manager_rankings_extraction(draft_file_path: str, output_path: str = None):
    """
    Load a PDF, extract elements, and generate visualization.
    """
    import pdfplumber
    
    if output_path is None:
        output_path = draft_file_path.replace(".pdf", "_extraction_viz.html")
    
    print(f"\n[VISUALIZATION] Loading PDF: {draft_file_path}")
    print(f"[VISUALIZATION] Output: {output_path}")
    
    try:
        with pdfplumber.open(draft_file_path) as pdf:
            # Use the manager_rankings_vs_peers page (usually first page with rankings)
            page = pdf.pages[0]
            
            # Extract elements
            elements = page.extract_text_lines() or []
            
            # Convert to dict format if needed
            elements_list = []
            for el in elements:
                if hasattr(el, '__dict__'):
                    # pdfplumber element
                    elements_list.append(el)
                else:
                    # Already dict
                    elements_list.append(el)
            
            print(f"[VISUALIZATION] Extracted {len(elements_list)} text elements from page")
            
            # Generate HTML
            html = create_page_visualization(elements_list)
            
            # Write to file
            with open(output_path, "w") as f:
                f.write(html)
            
            print(f"[VISUALIZATION] HTML visualization saved to: {output_path}")
            return output_path
    
    except Exception as e:
        print(f"[VISUALIZATION ERROR] {str(e)}")
        import traceback
        traceback.print_exc()
        return None
