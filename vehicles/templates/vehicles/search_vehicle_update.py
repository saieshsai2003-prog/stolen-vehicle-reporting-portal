import re

with open(r'd:\StolenVehiclePortal\vehicles\templates\vehicles\search_vehicle.html', 'r', encoding='utf-8') as f:
    content = f.read()

navbar_css = """
        /* =========================
           NAVBAR
        ========================= */

        .navbar {
            height: 76px;
            background: rgba(4, 18, 38, 0.96);
            display: flex;
            align-items: center;
            padding: 0 3%;
            position: relative;
            z-index: 10;
            border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            box-shadow: 0 5px 20px rgba(0, 0, 0, 0.18);
        }

        .logo {
            display: flex;
            align-items: center;
            flex-shrink: 0;
        }

        .logo img {
            width: 380px;
            height: 180px;
            object-fit: contain;
            object-position: left center;
            filter: brightness(0) invert(1);
        }

        .nav-links {
            margin-left: auto;
            display: flex;
            align-items: center;
            gap: 30px;
        }

        .nav-links a {
            color: #dce9f6;
            text-decoration: none;
            font-size: 14px;
            font-weight: 500;
            transition: 0.25s;
        }

        .nav-links a:hover {
            color: #38a8ff;
        }

        /* LOGIN */
        .login-btn {
            border: 1px solid #4daeff;
            padding: 10px 21px;
            border-radius: 7px;
            color: white !important;
        }

        .login-btn:hover {
            background: rgba(56, 168, 255, 0.12);
        }

        /* REGISTER */
        .register-btn {
            background: linear-gradient(135deg, #087df5, #0067d9);
            padding: 11px 22px;
            border-radius: 7px;
            color: white !important;
            box-shadow: 0 5px 15px rgba(8, 125, 245, 0.25);
        }

        .register-btn:hover {
            transform: translateY(-1px);
            box-shadow: 0 8px 20px rgba(8, 125, 245, 0.35);
        }
        
        @media (max-width: 1050px) {
            .nav-links {
                gap: 17px;
            }
        }
        
        @media (max-width: 750px) {
            .navbar {
                height: auto;
                padding: 15px 5%;
            }
            .logo img {
                width: 165px;
            }
            .nav-links {
                display: none;
            }
        }
"""

navbar_html = """
    <!-- =========================
         NAVIGATION
    ========================= -->
    <nav class="navbar">
        <div class="logo">
            <img src="{% static 'images/logo.png' %}" alt="Stolen Vehicle Portal Logo">
        </div>
        <div class="nav-links">
            <a href="{% url 'home' %}">Home</a>
            <a href="{% url 'about' %}">About Us</a>
            <a href="{% url 'contact' %}">Contact</a>
            <a href="{% url 'login' %}" class="login-btn">Login</a>
            <a href="{% url 'register' %}" class="register-btn">Register</a>
        </div>
    </nav>
    <div style="flex: 1; display: flex; align-items: center; justify-content: center; padding: 30px;">
"""

# Replace body css
old_body_css = """        body {

            min-height: 100vh;

            display: flex;

            align-items: center;

            justify-content: center;

            background:
                linear-gradient(135deg,
                    #061b38 0%,
                    #0a2d55 50%,
                    #031226 100%);

            padding: 30px;
        }"""

new_body_css = """        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            background: linear-gradient(135deg, #061b38 0%, #0a2d55 50%, #031226 100%);
        }
"""

content = re.sub(r'body\s*{[^}]*}', new_body_css, content, count=1)

# Ensure {% load static %} is present at the top
if '{% load static %}' not in content:
    content = content.replace('<!DOCTYPE html>', '{% load static %}\n<!DOCTYPE html>')

# Inject navbar css
content = content.replace('</style>', navbar_css + '\n    </style>')

# Inject navbar html right after <body>
content = re.sub(r'(<body>\s*)', r'\1' + navbar_html, content)

# Change the "Back to Login" to "Back to Homepage"
content = re.sub(
    r'<a href="{% url \'login\' %}" class="back-link">\s*← Back to Login\s*</a>',
    r'<a href="{% url \'home\' %}" class="back-link">\n            ← Back to Homepage\n        </a>',
    content
)

# close the new flex wrapper before </body>
content = content.replace('</body>', '    </div>\n</body>')

with open(r'd:\StolenVehiclePortal\vehicles\templates\vehicles\search_vehicle.html', 'w', encoding='utf-8') as f:
    f.write(content)

print("Update complete")
