import re

with open(r'd:\StolenVehiclePortal\vehicles\templates\vehicles\admin_report_detail.html', 'r', encoding='utf-8') as f:
    content = f.read()

leaflet_css = """
    <!-- Leaflet CSS -->
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
"""

map_css = """
        /* Map Styles */
        #locationMap {
            height: 400px;
            width: 100%;
            border-radius: 8px;
            margin-top: 15px;
            border: 1px solid #cbd5e1;
        }
        
        .map-btn-container {
            margin-top: 15px;
            text-align: center;
        }
        
        .btn-google-maps {
            display: inline-block;
            background: #4285F4;
            color: white;
            padding: 10px 20px;
            border-radius: 6px;
            text-decoration: none;
            font-weight: 600;
            font-size: 14px;
            transition: background 0.2s;
        }
        
        .btn-google-maps:hover {
            background: #3367d6;
            color: white;
        }
"""

map_html = """
                <div class="card" style="margin-bottom: 0;">
                    <div class="card-title">📍 Exact Theft Location</div>
                    {% if report.latitude and report.longitude %}
                        <div class="details-grid">
                            <div class="detail-item" style="grid-column: 1 / -1;">
                                <span class="detail-label">Address</span>
                                <span class="detail-value">{{ report.theft_location }}</span>
                            </div>
                            <div class="detail-item">
                                <span class="detail-label">Latitude</span>
                                <span class="detail-value" id="lat-val">{{ report.latitude }}</span>
                            </div>
                            <div class="detail-item">
                                <span class="detail-label">Longitude</span>
                                <span class="detail-value" id="lng-val">{{ report.longitude }}</span>
                            </div>
                        </div>
                        
                        <div id="locationMap"></div>
                        
                        <div class="map-btn-container">
                            <a href="https://www.google.com/maps?q={{ report.latitude }},{{ report.longitude }}" target="_blank" class="btn-google-maps">
                                🗺️ Open in Google Maps
                            </a>
                        </div>
                    {% else %}
                        <div class="details-grid">
                            <div class="detail-item" style="grid-column: 1 / -1;">
                                <span class="detail-label">Address</span>
                                <span class="detail-value">{{ report.theft_location }}</span>
                            </div>
                        </div>
                        <div style="margin-top: 15px; padding: 15px; background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; color: #92400e; font-size: 14px;">
                            Exact GPS location is not available for this report.
                        </div>
                    {% endif %}
                </div>
"""

map_js = """
    <!-- Leaflet & MapLibre JS -->
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script src="https://unpkg.com/maplibre-gl@5/dist/maplibre-gl.js"></script>
    <script src="https://unpkg.com/@maplibre/maplibre-gl-leaflet@0.0.22/leaflet-maplibre-gl.js"></script>

    <script>
        document.addEventListener("DOMContentLoaded", function() {
            var latStr = "{{ report.latitude|default:'' }}";
            var lngStr = "{{ report.longitude|default:'' }}";
            var locAddr = "{{ report.theft_location|escapejs }}";
            
            if (latStr && lngStr) {
                var latitude = parseFloat(latStr);
                var longitude = parseFloat(lngStr);
                
                var locationMap = L.map("locationMap").setView([latitude, longitude], 17);
                
                L.maplibreGL({
                    style: "https://tiles.openfreemap.org/styles/liberty"
                }).addTo(locationMap);
                
                var locationMarker = L.marker([latitude, longitude]).addTo(locationMap);
                
                locationMarker.bindPopup(
                    "<b>Reported Theft Location</b><br>" +
                    "Address: " + locAddr + "<br>" +
                    "Latitude: " + latitude.toFixed(7) + "<br>" +
                    "Longitude: " + longitude.toFixed(7)
                );
            }
        });
    </script>
"""

if "leaflet.css" not in content:
    content = content.replace('</title>', '</title>\n' + leaflet_css)

if "Map Styles" not in content:
    content = content.replace('</style>', map_css + '\n    </style>')

if "Exact Theft Location" not in content:
    # We want to add it to the right column, maybe between "Vehicle Specifications" and "Officer Assignment & Remarks"
    content = content.replace(
        '<div class="card" style="margin-bottom: 0; flex-grow: 1;">',
        map_html + '\n                <div class="card" style="margin-bottom: 0; flex-grow: 1;">',
        1
    )

if "Leaflet & MapLibre JS" not in content:
    content = content.replace('</body>', map_js + '\n</body>')

with open(r'd:\StolenVehiclePortal\vehicles\templates\vehicles\admin_report_detail.html', 'w', encoding='utf-8') as f:
    f.write(content)

print("Update complete")
