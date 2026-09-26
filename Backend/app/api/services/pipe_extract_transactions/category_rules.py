import re
from collections import defaultdict
import pandas as pd
from typing import Optional, Tuple, Dict, Any, List

CATEGORY_RULES = [
    # Nómina
    (r'INDRA', 'Nómina', 'INDRA'),
    (r'AIRBUS', 'Nómina', 'AIRBUS'),
    (r'ING.Y ECON.DEL TRANSPORTE', 'Nómina', 'INECO'),
    (r'NóMINA', 'Nómina', 'EX-EMPRESA'),
    (r'PENSION DE TESORERIA GENERAL DE LA SEGURIDAD SOCIAL', 'Nómina', 'Pensión'),

    # Bizum
    (r'BIZUM', 'Bizum', None),

    # Suministros
    (r'RECIBO AGUA|CANAL DE ISABEL', 'Suministros', 'Agua'),
    (r'COMERCIALIZADORA RE 0053', 'Suministros', 'Luz'),
    (r'NATURGY', 'Suministros', 'Gas'),
    (r'CURENERG', 'Suministros', 'Gas'),
    (r'GAS POWER', 'Suministros', 'Gas'),
    (r'DIGI SPAIN TELECOM', 'Suministros', 'Telefono'),
    (r'TELEFONICA MOVILES SA', 'Suministros', 'Telefono'),
    (r'TELEFONICA DE ESPANA SAU', 'Suministros', 'Telefono'),
    (r'COMUNIDAD PROPIETARIOS|COM\. PROP', 'Suministros', 'Comunidad'),
    (r'RECIBO CDAD. PROP. PSO. EXTREMADURA 407', 'Suministros', 'Comunidad'),

    # BienEstar
    (r'WELLHUB|DREAMFIT|DEPORTIVO', 'BienEstar', 'Gimnasio'),
    (r'BEARBERO EMBAJADORES', 'BienEstar', 'Peluquero'),
    (r'PELUQUER', 'BienEstar', 'Peluquero'),
    (r'DOUGLAS', 'BienEstar', 'Douglas'),
    (r'DRUNI', 'BienEstar', 'Druni'),
    (r'NOTINO', 'BienEstar', 'Notino'),
    (r'PRIMOR', 'BienEstar', 'Primor'),
    (r'APPLE.COMÑBILL', 'BienEstar', 'Apple'),
    (r'XANA DENTAL', 'BienEstar', 'Dentista'),
    (r'HSN STORE', 'BienEstar', 'HSN'),
    (r'FARMACIA', 'BienEstar', 'Farmacia'),
    (r'HIERBA EN FLOR', 'BienEstar', 'Flores_Lucia'),
    (r'BOOKING', 'BienEstar', 'Booking'),

    # FORMACIÓN
    (r'CURSOR', 'Formación', 'Cursor'),
    (r'CLAUDE', 'Formación', 'Claude'),
    (r'MRDOMAIN', 'Formación', 'DominioWeb'),

    # OCIO
    (r'KINEPOLIS', 'OCIO', 'Kinepolis'),
    (r'ADMON LOTERIA', 'OCIO', 'Lotería'),
    (r'BATERIA', 'OCIO', 'Bateria'),
    (r'BATE .', 'OCIO', 'Bateria'),
    (r'LOTERIA', 'OCIO', 'Lotería'),
    (r'SERVICE NAVIGO', 'OCIO', 'Viaje_Paris'),
    (r'MARTA COTS PUJ', 'OCIO', 'Viaje_Paris'),
    (r'LE PETIT VEND', 'OCIO', 'Viaje_Paris'),
    (r'LA DAME DE PARIS', 'OCIO', 'Viaje_Paris'),
    (r'SETE - SOCI', 'OCIO', 'Viaje_Paris'),
    (r'EIFFEL TERRASSE', 'OCIO', 'Viaje_Paris'),
    (r'BOUILLON PIGALLE', 'OCIO', 'Viaje_Paris'),
    (r'ANTTRIPCOM', 'OCIO', 'Viajes'),
    (r'RYANAIR ', 'OCIO', 'Ryanair'),
    (r'ENTRADAS ', 'OCIO', 'Conciertos'),




    

    # Seguros
    (r'IBERVIDA', 'Seguros', 'Vida'),
    (r'OPERACION CSV', 'Seguros', 'Hogar'),
    (r'SEGURO', 'Seguros', None),
    (r'FIATC MUTUA DE SEGUROS Y REASEGUROS', 'Seguros', 'Fiatc'),

    # Vivienda
    (r'HIPOTECA|OPERACION PRESTAMO-CREDITO-AVAL', 'Vivienda', 'Hipoteca'),

    # Transporte
    (r'REPSOL|CEPSA|BP |SHELL|GASOLINER', 'Transporte', 'Gasolina'),
    (r'TPV VALDEBERNARDO', 'Transporte', 'Gasolina'),
    (r'VALDEBERNARDO', 'Transporte', 'Gasolina'),
    (r'GASLOWCOST', 'Transporte', 'Gasolina'),
    (r'PETROPRIX', 'Transporte', 'Gasolina'),
    (r'PETRODIS SL', 'Transporte', 'Gasolina'),
    (r'TAXI|BLA BLA', 'Transporte', 'Taxi'),
    (r'CABIFY', 'Transporte', 'CABIFY'),
    (r'UBER', 'Transporte', 'UBER'),
    (r'RENFE|METRO|EMT|AUTOBUS', 'Transporte', 'Transporte Público'),
    (r'EASYPARK', 'Transporte', 'EASYPARK'),
    (r'PARKING', 'Transporte', 'PARKING'),
    (r'AMOVENS', 'Transporte', 'Amovens_Alquiler_Furgo'),
    (r'METRO', 'Transporte', 'Metro'),
    (r'APP CRTM', 'Transporte', 'Metro'),
    (r'SEITT', 'Transporte', 'Peaje'),
    (r'VIA-T', 'Transporte', 'Peaje'),
    (r'CASTELLANA DE AUTOPISTAS', 'Transporte', 'Peaje'),
    (r'CASTELLANA DE AUTOP', 'Transporte', 'Peaje'),
    (r'AP-6', 'Transporte', 'Peaje'),
    (r'AURGI', 'Transporte', 'Taller'),

    # Hogar
    (r'JYSK', 'Hogar', 'JYSK'),
    (r'IKEA', 'Hogar', 'IKEA'),
    (r'LEROY', 'Hogar', 'LEROY MERLIN'),
    (r'HIPERHOGAR', 'Hogar', None),
    (r'ALIEXPRESS', 'Hogar', 'AliExpress'),
    (r'AMAZON', 'Hogar', 'Amazon'),
    (r'OBRAMAT|OBRAMAT\.ES', 'Hogar', 'Obramat'),
    (r'HOGARDEXTER', 'Hogar', 'Hogardexter'),
    (r'CMB SUPERKIT', 'Hogar', 'Centro Maderero Valdebernardo'),
    (r'RESTANTE MESA LU', 'Hogar', 'Mesa'),
    (r'PINTURA', 'Hogar', 'Pintura'),
    (r'GROUPE SEB IBERICA', 'Hogar', 'Sartenes'),
    (r'MIMMA GALLERY', 'Hogar', 'Sofá'),
    (r'PAPELERIA', 'Hogar', ' Papeleria'),


    # Supermercados
    (r'CARREF', 'Supermercado', 'Carrefour'),
    (r'MARKET ALUCHE', 'Supermercado', 'Carrefour'),
    (r'MERCADONA', 'Supermercado', 'Mercadona'),
    (r'LIDL', 'Supermercado', 'Lidl'),
    (r'ALDI', 'Supermercado', 'Aldi'),
    (r'DIA', 'Supermercado', 'Dia'),
    (r'AUCHAN', 'Supermercado', 'Alcampo'),
    (r'ALCAMPO', 'Supermercado', 'Alcampo'),
    (r'AHORRAMAS', 'Supermercado', 'Ahorramas'),
    (r'CARNICAS', 'Supermercado', 'Carniceria'),
    (r'CARNICERIA', 'Supermercado', 'Carniceria'),
    (r'LA VIDA VERDE', 'Supermercado', 'General'),
    (r'UNIDE MARKET', 'Supermercado', 'Unide'),
    (r'LUPA', 'Supermercado', 'Lupa'),
    (r'KIWOKO', 'Supermercado', 'Kiwoko'),
    (r'LI DA SUPERESTRELLA', 'Supermercado', 'Bazar'),
    

    
    # Restaurantes (específicos antes del patrón genérico RESTAURANTE|BAR|…)
    (r'DI CARLO', 'Restaurantes', 'Pizzeria Di Carlo'),
    (r'PIZZ CARLOS', 'Restaurantes', 'Pizzeria Di Carlo'),
    (r'BURGER KING', 'Restaurantes', 'Burger King'),
    (r'DEEVENTOSS', 'Restaurantes', 'DeEventoss'),
    (r'DELIKIA', 'Restaurantes', 'DELIKIA CAFE'),
    (r'SIEMENS GETAFE', 'Restaurantes', 'Siemens CAFE'),
    (r'GARELOS', 'Restaurantes', 'Cena EMPRESA GARELOS'),
    (r'LABRANZA', 'Restaurantes', 'La Labranza'),
    (r'MARIMER', 'Restaurantes', 'Marimer'),
    (r'MESON ORO Y PLATA', 'Restaurantes', 'INDRA_Meson_Oro_Y_Plata'),
    (r'PILAR AKANEYA', 'Restaurantes', 'PILAR AKANEYA'),
    (r'UBER EATS', 'Restaurantes', 'UBER EATS'),
    
    (r'COCHINITA LOCA', 'Restaurantes', 'Cochinita Mex'),
    (r'COFFEE', 'Restaurantes', 'Cafe'),
    (r'DOMINOS PIZZA', 'Restaurantes', 'Dominos Pizza'),
    (r'LA GRUTA', 'Restaurantes', 'La Gruta'),
    (r'RESTAURANTE LA VENTA,SAN FERNANDO', 'Restaurantes', 'Indra comida'),
    (r'RTE NACIONES,SAN FERNANDO', 'Restaurantes', 'Indra comida'),
    (r'NACIONES,SAN FERNANDO', 'Restaurantes', 'Indra comida'),
    (r'SERUNION', 'Restaurantes', 'Cafe'),
    (r'TASTE', 'Restaurantes', 'Indra comida'),
    (r'CUA CUA EL PATO', 'Restaurantes', 'Pasteleria CUA CUA'),
    (r'GLOVO', 'Restaurantes', 'Glovo'),
    (r'DELINAS INECO EGEO', 'Restaurantes', 'Ineco_Desayuno'),
    (r'HUANG', 'Restaurantes', 'Huang Bao'),
    (r'STARBUCKS', 'Restaurantes', 'Starbucks'),
    (r'DEHESA PARTENON', 'Restaurantes', 'Dehesa'),
    (r'CALBENTA RESTAURANT', 'Restaurantes', 'Calventa'),
    (r'RESTAURANTE|RESTAURANT|TABERNA|BAR|CERVECERIA|CAFETERIA|CONSUMICI|RTE ', 'Restaurantes', None),
    (r'SUSHI|RAMEN|UDON|BAO', 'Restaurantes', 'Japones'),


    # Ropa
    (r'ZARA', 'Ropa', 'ZARA'),
    (r'H&M', 'Ropa', 'H&M'),
    (r'PULL', 'Ropa', 'PULL&BEAR'),
    (r'BERSHKA', 'Ropa', 'BERSHKA'),
    (r'MANGO', 'Ropa', 'MANGO'),
    (r'PRIMARK', 'Ropa', 'PRIMARK'),
    (r'JACK JONES', 'Ropa', 'JACK & JONES'),
    (r'ALVARO MORENO', 'Ropa', 'ALVARO MORENO'),
    (r'SINGULARU', 'Ropa', 'Singularu'),
    (r'UNIQLO', 'Ropa', 'UNIQLO'),
    (r'MILFSHAKES', 'Ropa', 'MILFSHAKES'),
    (r'EL CORTE INGLES', 'Ropa', 'EL CORTE INGLES'),
    (r'LEFTIES', 'Ropa', 'LEFTIES'),
    (r'STRADIVARIUS', 'Ropa', 'STRADIVARIUS'),
    (r'PARFOIS', 'Ropa', 'PARFOIS'),
    (r'OYSHO', 'Ropa', 'OYSHO'),
    (r'ASOS', 'Ropa', 'ASOS'),
    (r'DECATHLON', 'Ropa', 'DECATHLON'),


    # Transferencias
    (r'TRANSFERENCIA INTERNA', 'Transferencia', 'Interna_Ibercaja'),
    (r'00000100067H663451', 'Transferencia', 'Aportacion_Conjunta_Lucia'),
    (r'00000001000000067H663450', 'Transferencia', 'Aportacion_Conjunta_Lucia'),
    (r'MYINVESTOR', 'Transferencia', 'MyInvestor'),
    (r'REVOLUT\*\*', 'Transferencia', 'Revolut'),
    (r'BBVA .', 'Transferencia', 'BBVA'),
    (r'ENVIADA DESDE REVOLUT', 'Transferencia', 'Revolut'),
    (r'TRANSFERENCIA', 'Transferencia', None),
    (r'UNA RECARGA DE APPLE PAY CON', 'Transferencia', 'Recarga'),
    (r'RETIRADA DE EFECTIVO', 'Transferencia', 'CAJERO'),
    (r'ALEJANDRO MARTÍN IGLESIAS', 'Transferencia', 'Revolut'),
    (r'AHORRO EN CUENTA', 'Transferencia', 'Ahorro'),

    # Banco
    (r'COMISION|LIQUIDACION INTERESES', 'Banco', None),

    # INVERSIONES
    (r'KRAKEN', 'INVERSIONES', 'Kraken'),
    (r'TAL ASSETS EUROPE LTD', 'INVERSIONES', 'Crypto_Revolut'),
]


def get_category_catalog_from_rules() -> Dict[str, Any]:
    """
    Lista de categorías y subcategorías usadas en las reglas del pipe (importación).
    Sirve al frontend (p. ej. Ajustes) para desplegables aunque el usuario no tenga
    aún movimientos en todas ellas.
    """
    subs_by_cat: Dict[str, set] = defaultdict(set)
    for _pattern, category, subcategory in CATEGORY_RULES:
        if not category:
            continue
        if subcategory:
            subs_by_cat[category].add(subcategory)
    # Valores habituales al clasificar manualmente / fallback del categorizador
    for label in ("Otro", "Otros", "otros"):
        subs_by_cat.setdefault(label, set())
    categories: List[str] = sorted(subs_by_cat.keys(), key=lambda x: (x.lower(), x))
    subcategories_by_category = {c: sorted(subs_by_cat[c]) for c in categories}
    return {
        "categories": categories,
        "subcategories_by_category": subcategories_by_category,
    }


def categorize_transaction(description: str, category_rules) -> Tuple[str, Optional[str]]:
    """Categoriza una transacción según las reglas definidas"""
    desc = description.upper()
    for pattern, category, subcategory in category_rules:
        if re.search(pattern, desc):
            return category, subcategory
    return "otros", None


def parse_restaurante(description: str) -> Optional[str]:
    """Extrae el nombre del restaurante de la descripción"""
    match = re.search(r'(RESTAURANTE|TABERNA|BAR|CERVECERIA|CAFETERIA)\s+(.+)$', description, re.IGNORECASE)
    return match.group(2).strip() if match else None


def parse_transferencia(description: str) -> Optional[str]:
    """Extrae información de la contraparte en transferencias"""
    for pattern in [r'desde\s+([^,]+)', r'ORDEN:\s*([^,]+)', r'BENEF:\s*([^,]+)']:
        match = re.search(pattern, description, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def parse_bizum(description: str) -> Tuple[Optional[str], Optional[str]]:
    """Extrae contacto y mensaje de transacciones Bizum"""
    contact = message = None
    
    m = re.search(r'(BENEF|ORDEN):\s*([^,]+)', description, re.IGNORECASE)
    if m:
        contact = m.group(2).strip()
    
    msg = re.search(r'BIZUM\s+(?:CARGO|ABONO).*?\s(.+?)\s*\.', description, re.IGNORECASE)
    if msg:
        message = msg.group(1).strip()
    
    return contact, message


def analyze_description(description: str, category_rules) -> Dict[str, Optional[str]]:
    """Analiza la descripción y extrae categoría, subcategoría y otros datos"""
    category, subcategory = categorize_transaction(description, category_rules)
    result = {
        "Categoria": category,
        "Subcategoria": subcategory,
        "Contraparte": None,
        "BizumMensaje": None,
    }
    
    if category == "bizum":
        contact, message = parse_bizum(description)
        result["Contraparte"] = result["Subcategoria"] = contact
        result["BizumMensaje"] = message

    elif category.lower() == "restaurantes" and not subcategory:
        name = parse_restaurante(description)
        result["Subcategoria"] = name

    elif category.lower() == "transferencia" and not subcategory:
        cp = parse_transferencia(description)
        result["Contraparte"] = cp
        if not subcategory:
            result["Subcategoria"] = cp
    
    return result


def classify_pluxee_expense(description: str) -> Tuple[str, Optional[str]]:
    """Gasto en tarjeta Pluxee: misma lógica que el resto de decoders (CATEGORY_RULES)."""
    result = analyze_description(description, CATEGORY_RULES)
    cat = (result.get("Categoria") or "otros").strip()
    sub = result.get("Subcategoria")
    if cat.lower() == "otros":
        cat = "Restaurantes"
        if not sub:
            sub = parse_restaurante(description)
        if not sub:
            desc = (description or "").strip()
            sub = (desc[:50] + "…") if len(desc) > 50 else (desc or "Restaurante")
    return cat, sub


def apply_unique_cuotes(df: pd.DataFrame) -> pd.DataFrame:
    """Aplica reglas específicas de categorización y elimina duplicados"""
    
    # Crear máscaras booleanas para todas las condiciones
    desc = df['Descripción'].str
    ref = df['Referencia']
    concepto = df['Concepto'].str
    
    #======================================================
    # Compra Inmueble - Asignaciones
    #======================================================
    rules = [
        (desc.contains('DONACION PARTE ALEX  ORDEN: ALEJANDRO MARTIN IGLESIAS', na=False), 'Compra_Inmueble', 'Donacion_Alex'),
        (desc.contains('DONACION A LUCIA ARANZANA SANCHEZ', na=False), 'Compra_Inmueble', 'Donacion_Lucia'),
        (desc.contains('PAGO HIPOTECA  ORDEN: ALEJANDRO MARTIN IGLESIAS', na=False), 'Compra_Inmueble', 'Aportación_Alex'),
        (desc.contains('APORTE LUCIA  ORDEN: LUCIA ARANZANA SANCHE', na=False), 'Compra_Inmueble', 'Aportación_Lucia'),
        (desc.contains('60103201400943H0000', na=False) & ref.str.contains('40094370000', na=False), 'Compra_Inmueble', 'Prestamo_Ibercaja'),
        (desc.contains('CANCELACION HIPOTECA', na=False) | desc.contains('TRANSMISION INMUEBLE', na=False), 'Compra_Inmueble', 'Transferencia_Marga'),
        (ref == '6010301400943', 'Compra_Inmueble', 'Provision_Fondos'),
        (concepto.contains('COMISIONES Y GASTOS VARIOS', na=False), 'Compra_Inmueble', 'Provision_Fondos'),
        (desc.contains('MOVIMIENTO CONJUNTA REVOLUT A CONJUNTA', na=False), 'Transferencia', 'Inicio_Conjunta_Revolut'),
    ]
    
    for mask, categoria, subcategoria in rules:
        df.loc[mask, ['Categoria', 'Subcategoria']] = [categoria, subcategoria]
    
    #======================================================
    # Eliminar transacciones duplicadas/innecesarias
    #======================================================
    eliminaciones = [
        desc.contains('PAGO HIPOTECA', na=False) & (ref == '6010303307165'),
        desc.contains('BENIGNO MARTIN GARCIA 06539399Q DONACION', na=False),
        desc.contains('ALEJANDRO MARTIN IGLESIAS 70943328N', na=False) & (ref == '653296441873'),
        desc.contains('ALEJANDRO MARTIN IGLESIAS 70943328N', na=False) & (ref == '653186134379'),
        desc.contains('DONACION PARTE ALEX', na=False) & (ref == '6010303307165'),
        desc.contains('LUCIA ME ECHA LA BRONCA', na=False),
    ]
    
    mask_eliminar = pd.Series([False] * len(df), index=df.index)
    for cond in eliminaciones:
        mask_eliminar |= cond
    
    return df[~mask_eliminar]