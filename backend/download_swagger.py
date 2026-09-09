import urllib.request
import os

print("Downloading Swagger UI static files...")
os.makedirs("static", exist_ok=True)

swagger_version = "5.9.0"
url_css = f"https://cdn.jsdelivr.net/npm/swagger-ui-dist@{swagger_version}/swagger-ui.css"
url_bundle = f"https://cdn.jsdelivr.net/npm/swagger-ui-dist@{swagger_version}/swagger-ui-bundle.js"

urllib.request.urlretrieve(url_css, "static/swagger-ui.css")
urllib.request.urlretrieve(url_bundle, "static/swagger-ui-bundle.js")

print("Download complete!")
