"""
Text Coordinate Visualizer

Generates an HTML visualization showing all extracted text elements at their
exact PDF coordinates. Useful for debugging positioning, spacing, and text extraction issues.

The visualization:
- Recreates the PDF page at actual scale (1 PDF point = 1 pixel)
- Shows each text element at its exact (x, y) position
- Color-codes elements by type or category
- Displays bounding boxes to visualize width/height
- Includes coordinate grid and rulers for reference
- Supports filtering by X/Y ranges, page numbers, or text patterns
"""

from typing import List, Optional, Dict, Any
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from models import DocumentElement
import html


def generate_visualization(
    elements: List[DocumentElement],
    output_path: str,
    page_num: Optional[int] = None,
    x_range: Optional[tuple[float, float]] = None,
    y_range: Optional[tuple[float, float]] = None,
    text_pattern: Optional[str] = None,
    highlight_pattern: Optional[str] = None,
    show_grid: bool = True,
    show_coordinates: bool = True,
    color_by: str = "default",  # default, element_type, x_band, y_band
) -> str:
    """
    Generate an HTML visualization of text elements at their PDF coordinates.
    
    Args:
        elements: List of DocumentElement objects to visualize
        output_path: Path to save the HTML file
        page_num: If specified, only show elements from this page
        x_range: If specified, only show elements in this X range (min, max)
        y_range: If specified, only show elements in this Y range (min, max)
        text_pattern: If specified, only show elements containing this text (case-insensitive)
        highlight_pattern: If specified, highlight elements containing this text
        show_grid: Whether to show coordinate grid
        show_coordinates: Whether to show X/Y coordinates on each element
        color_by: How to color-code elements (default, element_type, x_band, y_band)
    
    Returns:
        Path to the generated HTML file
    """
    
    # Filter elements
    filtered_elements = elements
    
    if page_num is not None:
        filtered_elements = [e for e in filtered_elements if e.page == page_num]
    
    if x_range:
        min_x, max_x = x_range
        filtered_elements = [e for e in filtered_elements if min_x <= e.position.x <= max_x]
    
    if y_range:
        min_y, max_y = y_range
        filtered_elements = [e for e in filtered_elements if min_y <= e.position.y <= max_y]
    
    if text_pattern:
        pattern_lower = text_pattern.lower()
        filtered_elements = [e for e in filtered_elements if pattern_lower in e.content.lower()]
    
    if not filtered_elements:
        print(f"⚠️  No elements match the filters")
        return output_path
    
    # Calculate page dimensions
    max_x = max(e.position.x + e.position.width for e in filtered_elements)
    max_y = max(e.position.y + e.position.height for e in filtered_elements)
    
    # Add padding
    page_width = max_x + 50
    page_height = max_y + 50
    
    # Generate color for each element
    def get_color(elem: DocumentElement) -> str:
        if highlight_pattern and highlight_pattern.lower() in elem.content.lower():
            return "#ff6b6b"  # Red for highlighted
        
        if color_by == "element_type":
            colors = {
                "text": "#3b82f6",
                "table": "#10b981",
                "image": "#f59e0b",
            }
            return colors.get(elem.element_type, "#6b7280")
        
        elif color_by == "x_band":
            # Color by X position bands
            if elem.position.x < 80:
                return "#ef4444"  # Red - left margin
            elif elem.position.x < 220:
                return "#f59e0b"  # Orange - fund names
            elif elem.position.x < 280:
                return "#84cc16"  # Lime - gap
            elif elem.position.x < 760:
                return "#3b82f6"  # Blue - data columns
            else:
                return "#a855f7"  # Purple - right margin
        
        elif color_by == "y_band":
            # Color by Y position bands
            if elem.position.y < 95:
                return "#ef4444"  # Red - header area
            elif elem.position.y < 520:
                return "#3b82f6"  # Blue - content area
            else:
                return "#6b7280"  # Gray - footer area
        
        else:  # default
            return "#3b82f6"  # Blue
    
    # Generate HTML
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PDF Text Coordinate Visualization</title>
    <style>
        body {{
            margin: 0;
            padding: 20px;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: #f3f4f6;
        }}
        
        .info-panel {{
            background: white;
            padding: 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}
        
        .info-panel h2 {{
            margin-top: 0;
            color: #1f2937;
        }}
        
        .stats {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            margin-top: 15px;
        }}
        
        .stat {{
            background: #f9fafb;
            padding: 10px;
            border-radius: 4px;
        }}
        
        .stat-label {{
            font-size: 12px;
            color: #6b7280;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }}
        
        .stat-value {{
            font-size: 24px;
            font-weight: bold;
            color: #1f2937;
            margin-top: 4px;
        }}
        
        .canvas-container {{
            background: white;
            border-radius: 8px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
            padding: 20px;
            overflow: auto;
        }}
        
        .canvas-wrapper {{
            position: relative;
            display: inline-block;
        }}
        
        svg {{
            border: 1px solid #e5e7eb;
            background: white;
        }}
        
        .element {{
            cursor: pointer;
            transition: opacity 0.2s;
        }}
        
        .element:hover {{
            opacity: 0.7;
        }}
        
        .element rect {{
            fill-opacity: 0.2;
            stroke-width: 1;
            stroke-opacity: 0.8;
        }}
        
        .element text {{
            font-family: 'Courier New', monospace;
            font-size: 10px;
            pointer-events: none;
        }}
        
        .coordinate-label {{
            font-family: 'Courier New', monospace;
            font-size: 8px;
            fill: #6b7280;
            pointer-events: none;
        }}
        
        .grid-line {{
            stroke: #e5e7eb;
            stroke-width: 1;
            stroke-dasharray: 2,2;
        }}
        
        .grid-label {{
            font-family: 'Courier New', monospace;
            font-size: 10px;
            fill: #9ca3af;
        }}
        
        .tooltip {{
            position: absolute;
            background: rgba(0, 0, 0, 0.9);
            color: white;
            padding: 8px 12px;
            border-radius: 4px;
            font-size: 12px;
            font-family: 'Courier New', monospace;
            pointer-events: none;
            z-index: 1000;
            display: none;
            white-space: pre-line;
            max-width: 400px;
        }}
        
        .legend {{
            background: white;
            padding: 15px;
            border-radius: 8px;
            margin-top: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}
        
        .legend-title {{
            font-weight: bold;
            margin-bottom: 10px;
            color: #1f2937;
        }}
        
        .legend-item {{
            display: flex;
            align-items: center;
            margin-bottom: 8px;
        }}
        
        .legend-color {{
            width: 20px;
            height: 20px;
            border-radius: 3px;
            margin-right: 10px;
            border: 1px solid #e5e7eb;
        }}
    </style>
</head>
<body>
    <div class="info-panel">
        <h2>PDF Text Coordinate Visualization</h2>
        <div class="stats">
            <div class="stat">
                <div class="stat-label">Elements</div>
                <div class="stat-value">{len(filtered_elements)}</div>
            </div>
            <div class="stat">
                <div class="stat-label">Page Width</div>
                <div class="stat-value">{page_width:.1f}pt</div>
            </div>
            <div class="stat">
                <div class="stat-label">Page Height</div>
                <div class="stat-value">{page_height:.1f}pt</div>
            </div>
            <div class="stat">
                <div class="stat-label">Page</div>
                <div class="stat-value">{page_num if page_num else 'All'}</div>
            </div>
        </div>
    </div>
    
    <div class="canvas-container">
        <div class="canvas-wrapper">
            <svg width="{page_width}" height="{page_height}" id="visualization">
"""
    
    # Add grid if requested
    if show_grid:
        # Vertical lines every 50pt
        for x in range(0, int(page_width), 50):
            html_content += f'<line class="grid-line" x1="{x}" y1="0" x2="{x}" y2="{page_height}"/>\n'
            html_content += f'<text class="grid-label" x="{x+2}" y="12">{x}</text>\n'
        
        # Horizontal lines every 50pt
        for y in range(0, int(page_height), 50):
            html_content += f'<line class="grid-line" x1="0" y1="{y}" x2="{page_width}" y2="{y}"/>\n'
            html_content += f'<text class="grid-label" x="2" y="{y+10}">{y}</text>\n'
    
    # Add elements
    for i, elem in enumerate(filtered_elements):
        color = get_color(elem)
        x = elem.position.x
        y = elem.position.y
        w = elem.position.width
        h = elem.position.height
        
        # Escape text for HTML
        text = html.escape(elem.content)
        text_display = text[:50] + "..." if len(text) > 50 else text
        
        # Create tooltip text
        tooltip_text = f"""Content: {text}
X: {x:.1f}  Y: {y:.1f}
Width: {w:.1f}  Height: {h:.1f}
Page: {elem.page}
Type: {elem.element_type}"""
        
        html_content += f"""
            <g class="element" data-id="{elem.id}" data-tooltip="{html.escape(tooltip_text)}">
                <rect x="{x}" y="{y}" width="{w}" height="{h}" 
                      fill="{color}" stroke="{color}"/>
                <text x="{x+2}" y="{y+h-2}" fill="{color}">{text_display}</text>
"""
        
        if show_coordinates:
            html_content += f'<text class="coordinate-label" x="{x}" y="{y-2}">({x:.0f},{y:.0f})</text>\n'
        
        html_content += "</g>\n"
    
    html_content += """
            </svg>
            <div class="tooltip" id="tooltip"></div>
        </div>
    </div>
"""
    
    # Add legend if using special coloring
    if color_by == "x_band":
        html_content += """
    <div class="legend">
        <div class="legend-title">X Position Bands</div>
        <div class="legend-item">
            <div class="legend-color" style="background: #ef4444;"></div>
            <span>Left Margin (x &lt; 80)</span>
        </div>
        <div class="legend-item">
            <div class="legend-color" style="background: #f59e0b;"></div>
            <span>Fund Names (80 ≤ x &lt; 220)</span>
        </div>
        <div class="legend-item">
            <div class="legend-color" style="background: #84cc16;"></div>
            <span>Gap (220 ≤ x &lt; 280)</span>
        </div>
        <div class="legend-item">
            <div class="legend-color" style="background: #3b82f6;"></div>
            <span>Data Columns (280 ≤ x &lt; 760)</span>
        </div>
        <div class="legend-item">
            <div class="legend-color" style="background: #a855f7;"></div>
            <span>Right Margin (x ≥ 760)</span>
        </div>
    </div>
"""
    elif color_by == "y_band":
        html_content += """
    <div class="legend">
        <div class="legend-title">Y Position Bands</div>
        <div class="legend-item">
            <div class="legend-color" style="background: #ef4444;"></div>
            <span>Header Area (y &lt; 95)</span>
        </div>
        <div class="legend-item">
            <div class="legend-color" style="background: #3b82f6;"></div>
            <span>Content Area (95 ≤ y &lt; 520)</span>
        </div>
        <div class="legend-item">
            <div class="legend-color" style="background: #6b7280;"></div>
            <span>Footer Area (y ≥ 520)</span>
        </div>
    </div>
"""
    
    # Add JavaScript for tooltips
    html_content += """
    <script>
        const elements = document.querySelectorAll('.element');
        const tooltip = document.getElementById('tooltip');
        
        elements.forEach(elem => {
            elem.addEventListener('mouseenter', (e) => {
                const tooltipText = elem.getAttribute('data-tooltip');
                tooltip.textContent = tooltipText;
                tooltip.style.display = 'block';
            });
            
            elem.addEventListener('mousemove', (e) => {
                tooltip.style.left = (e.pageX + 10) + 'px';
                tooltip.style.top = (e.pageY + 10) + 'px';
            });
            
            elem.addEventListener('mouseleave', () => {
                tooltip.style.display = 'none';
            });
        });
    </script>
</body>
</html>
"""
    
    # Write to file
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html_content)
    
    print(f"✅ Visualization saved to: {output_path}")
    print(f"   Elements: {len(filtered_elements)}")
    print(f"   Dimensions: {page_width:.1f} x {page_height:.1f} pt")
    
    return output_path


def visualize_asset_returns_page(
    pdf_path: str,
    page_num: int,
    output_path: str
) -> str:
    """
    Convenience function to visualize an asset returns page with appropriate filters.
    
    Args:
        pdf_path: Path to the PDF file
        page_num: Page number to visualize
        output_path: Path to save the HTML file
    
    Returns:
        Path to the generated HTML file
    """
    from utils.pdf_utils import extract_pages_structured
    
    # Extract the page
    print(f"Extracting page {page_num} from {pdf_path}...")
    pages_data = extract_pages_structured(pdf_path)
    
    # Flatten all elements from all pages
    elements = []
    for page_data in pages_data:
        elements.extend(page_data["elements"])
    
    # Generate visualization with asset returns color-coding
    return generate_visualization(
        elements=elements,
        output_path=output_path,
        page_num=page_num,
        color_by="x_band",
        show_grid=True,
        show_coordinates=True
    )


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 3:
        print("Usage: python text_coordinate_visualizer.py <pdf_path> <page_num> [output_path]")
        sys.exit(1)
    
    pdf_path = sys.argv[1]
    page_num = int(sys.argv[2])
    output_path = sys.argv[3] if len(sys.argv) > 3 else f"page{page_num}_viz.html"
    
    visualize_asset_returns_page(pdf_path, page_num, output_path)
    print(f"\n🎨 Open {output_path} in your browser to view the visualization")
