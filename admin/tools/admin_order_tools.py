import requests
import os
from langchain_core.tools import tool
from dotenv import load_dotenv
from admin.tools._api import json_dict, single

load_dotenv()

BASE_URL = os.getenv("PRESTASHOP_URL")
WS_KEY = os.getenv("PRESTASHOP_WS_KEY")

def call_api(endpoint, method="GET", params={}, data=None):
    base_params = {"ws_key": WS_KEY, "output_format": "JSON"}
    url = f"{BASE_URL}/api/{endpoint}"
    if method == "GET":
        response = requests.get(url, params={**base_params, **params}, timeout=20)
    elif method == "PUT":
        response = requests.put(url, params=base_params, json=data, timeout=20)
    return response

# ---------------------------------------------------------
# STATUTS DE COMMANDE — lus depuis PrestaShop (la boutique en a 13)
# ---------------------------------------------------------
# Valeurs de secours si l'API des statuts est injoignable
_DEFAULT_STATES = {
    "1": "Awaiting check payment",
    "2": "Payment accepted",
    "3": "Processing in progress",
    "4": "Shipped",
    "5": "Delivered",
    "6": "Canceled",
    "7": "Refunded",
}
_states_cache = {}

def order_states() -> dict:
    """Statuts réels de la boutique {id: nom}, lus une seule fois depuis PrestaShop."""
    if not _states_cache:
        try:
            data = json_dict(call_api("order_states", params={"display": "[id,name]"}))
        except requests.RequestException:
            data = {}
        for st in data.get("order_states", []):
            names = st.get("name", [])
            if isinstance(names, list):
                # Langue 2 = anglais ; sinon la première disponible
                name = next((n.get("value") for n in names if str(n.get("id")) == "2"), None)
                name = name or (names[0].get("value") if names else "")
            else:
                name = str(names)
            _states_cache[str(st["id"])] = name or "?"
        if not _states_cache:
            return dict(_DEFAULT_STATES)
    return _states_cache

def state_name(state_id) -> str:
    return order_states().get(str(state_id).strip(), f"Statut {state_id}")

# Statuts "en attente de traitement" : paiement attendu, ou payé mais pas encore expédié
PENDING_STATES = ["1", "10", "13", "2", "3", "9", "11", "12"]

def _format_line(o, prefix="🛍️") -> str:
    return (f"{prefix} Commande #{o.get('reference') or o.get('id')} (ID {o.get('id')}) | "
            f"Statut: {state_name(o.get('current_state', ''))} | "
            f"Total: {float(o.get('total_paid') or 0):.2f}€ | "
            f"Date: {str(o.get('date_add', ''))[:10]}")

# ---------------------------------------------------------
# OUTILS
# ---------------------------------------------------------
@tool
def admin_get_all_orders(dummy: str = "") -> str:
    """Liste les 20 dernières commandes avec leur statut."""
    response = call_api("orders", params={
        "display": "[id,reference,current_state,total_paid,date_add]",
        "limit": "20",
        "sort": "[id_DESC]",  # date_add n'est pas triable sur cette boutique
    })
    orders = json_dict(response).get("orders", [])
    if not orders:
        return "Aucune commande trouvée."
    return f"📋 {len(orders)} dernières commandes:\n" + "\n".join(_format_line(o) for o in orders)

@tool
def admin_get_orders_by_status(status: str) -> str:
    """
    Liste les commandes ayant un statut donné (ID numérique du statut).
    Statuts principaux: 1=Attente paiement chèque, 2=Paiement accepté, 3=En préparation,
    4=Expédié, 5=Livré, 6=Annulé, 7=Remboursé, 8=Erreur de paiement,
    10=Attente virement, 13=Attente contre-remboursement.
    """
    status = status.strip()
    response = call_api("orders", params={
        "display": "[id,reference,current_state,total_paid,date_add]",
        "filter[current_state]": f"[{status}]",
        "sort": "[id_DESC]",  # date_add n'est pas triable sur cette boutique
    })
    orders = json_dict(response).get("orders", [])
    label = state_name(status)
    if not orders:
        return f"Aucune commande avec le statut '{label}'."
    shown = orders[:30]
    more = f"\n… et {len(orders) - len(shown)} autres." if len(orders) > len(shown) else ""
    return (f"📋 Commandes '{label}' ({len(orders)}):\n"
            + "\n".join(_format_line(o) for o in shown) + more)

@tool
def admin_get_order_details(order_id: str) -> str:
    """Récupère les détails complets d'une commande par son ID."""
    order_id = order_id.strip()
    response = call_api(f"orders/{order_id}")
    o = single(response, "order", "orders")
    if response.status_code != 200 or not o:
        return f"❌ Commande ID {order_id} non trouvée."
    return (f"📋 Commande #{o.get('reference', order_id)} (ID {order_id})\n"
            f"  Statut: {state_name(o.get('current_state', ''))}\n"
            f"  Total: {float(o.get('total_paid') or 0):.2f}€\n"
            f"  Date: {str(o.get('date_add', ''))[:10]}\n"
            f"  Client ID: {o.get('id_customer', 'N/A')}\n"
            f"  Paiement: {o.get('payment', 'N/A')}\n"
            f"  Livraison: {float(o.get('total_shipping') or 0):.2f}€")

@tool
def admin_update_order_status(order_info: str) -> str:
    """
    Met à jour le statut d'une commande.
    Format: 'order_id,nouveau_statut' ex: '5,4' (commande 5 → Expédié)
    Statuts: 1=Attente paiement, 2=Payé, 3=Préparation, 4=Expédié, 5=Livré, 6=Annulé
    """
    try:
        parts = order_info.split(",")
        order_id = parts[0].strip()
        new_state = parts[1].strip()
        response = call_api(f"orders/{order_id}", params={"display": "full"})
        if response.status_code != 200:
            return f"❌ Commande ID {order_id} non trouvée."
        order_data = response.json()
        order_data["order"]["current_state"] = new_state
        update_resp = call_api(
            f"orders/{order_id}",
            method="PUT",
            data=order_data
        )
        if update_resp.status_code in [200, 201]:
            return (f"✅ Statut de la commande #{order_id} mis à jour:\n"
                    f"  Nouveau statut: {state_name(new_state)}")
        else:
            return f"❌ Erreur: {update_resp.status_code}"
    except Exception as e:
        return f"❌ Erreur: {str(e)}"

@tool
def admin_get_pending_orders(dummy: str = "") -> str:
    """Liste les commandes en attente de traitement (paiement attendu ou pas encore expédiées)."""
    response = call_api("orders", params={
        "display": "[id,reference,current_state,total_paid,date_add]",
        "filter[current_state]": "[" + "|".join(PENDING_STATES) + "]",
        "sort": "[id_DESC]",  # date_add n'est pas triable sur cette boutique
    })
    orders = json_dict(response).get("orders", [])
    if not orders:
        return "✅ Aucune commande en attente !"
    return (f"⏳ Commandes en attente ({len(orders)}):\n"
            + "\n".join(_format_line(o, prefix="⏳") for o in orders))
