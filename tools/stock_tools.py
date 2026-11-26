import requests
import os
from langchain_core.tools import tool
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("PRESTASHOP_URL")
WS_KEY = os.getenv("PRESTASHOP_WS_KEY")

def call_api(endpoint, params={}):
    base_params = {
        "ws_key": WS_KEY,
        "output_format": "JSON"
    }
    response = requests.get(f"{BASE_URL}/api/{endpoint}", params={**base_params, **params}, timeout=15)
    return response.json()

from tools.product_tools import normalize_product


def _stock_by_product():
    """Dictionnaire {id_produit (str): quantité}."""
    stock_data = call_api("stock_availables", {"display": "[id_product,quantity]"})
    return {
        str(s["id_product"]): int(s["quantity"])
        for s in stock_data.get("stock_availables", [])
    }


def _all_products():
    data = call_api("products", {"display": "[id,name,price,reference]"})
    return [normalize_product(p) for p in data.get("products", [])]


@tool
def check_product_stock(product_name: str) -> str:
    """Vérifie si un produit précis est disponible en stock (nom ou référence, ex: 'SUF-0031')."""
    query = product_name.strip().lower()
    products = _all_products()
    # Référence exacte d'abord, puis recherche dans le nom
    results = [p for p in products if str(p["reference"]).lower() == query] or [
        p for p in products if query in p["name"].lower()
    ]
    if not results:
        return "Produit non trouvé."

    product = results[0]
    stock_data = call_api("stock_availables", {
        "display": "[id,id_product,quantity]",
        "filter[id_product]": product["id"],
    })
    stocks = stock_data.get("stock_availables", [])
    if not stocks:
        return f"Impossible de vérifier le stock pour {product['name']}."

    quantity = int(stocks[0]["quantity"])
    label = f"{product['name']} (Réf: {product['reference']})"
    if quantity > 0:
        return f"✅ {label} est disponible en stock."
    return f"❌ {label} est actuellement en rupture de stock."


@tool
def get_all_available_products(dummy: str = "") -> str:
    """Retourne tous les produits disponibles en stock."""
    stock = _stock_by_product()
    available = [p for p in _all_products() if stock.get(str(p["id"]), 0) > 0]
    if not available:
        return "Aucun produit disponible en stock actuellement."
    return "\n".join(
        f"- {p['name']} | Réf: {p['reference']} | Prix: {p['price']} € | ✅ En stock"
        for p in available
    )


@tool
def get_out_of_stock_products(dummy: str = "") -> str:
    """Retourne tous les produits en rupture de stock."""
    stock = _stock_by_product()
    out_of_stock = [p for p in _all_products() if stock.get(str(p["id"]), 0) <= 0]
    if not out_of_stock:
        return "Tous les produits sont disponibles en stock !"
    return "\n".join(
        f"- {p['name']} | Réf: {p['reference']} | ❌ Rupture de stock"
        for p in out_of_stock
    )
