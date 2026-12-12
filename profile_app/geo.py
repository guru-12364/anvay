import math

from .models import GardenerLocation

# Deterministic coordinate hubs for major Indian botanical hubs & neighborhoods
_CITY_COORDS = [
    ('lalbagh', (12.9507, 77.5848, 'Bengaluru')),
    ('indiranagar', (12.9784, 77.6408, 'Bengaluru')),
    ('koramangala', (12.9352, 77.6245, 'Bengaluru')),
    ('jayanagar', (12.9250, 77.5938, 'Bengaluru')),
    ('hsr', (12.9121, 77.6446, 'Bengaluru')),
    ('whitefield', (12.9698, 77.7500, 'Bengaluru')),
    ('bengaluru', (12.9716, 77.5946, 'Bengaluru')),
    ('bangalore', (12.9716, 77.5946, 'Bengaluru')),
    ('koregaon', (18.5362, 73.8940, 'Pune')),
    ('kothrud', (18.5074, 73.8077, 'Pune')),
    ('baner', (18.5590, 73.7868, 'Pune')),
    ('pune', (18.5204, 73.8567, 'Pune')),
    ('bandra', (19.0596, 72.8295, 'Mumbai')),
    ('andheri', (19.1136, 72.8697, 'Mumbai')),
    ('mumbai', (19.0760, 72.8777, 'Mumbai')),
    ('navrangpura', (23.0374, 72.5612, 'Ahmedabad')),
    ('ahmedabad', (23.0225, 72.5714, 'Ahmedabad')),
    ('delhi', (28.6139, 77.2090, 'New Delhi')),
    ('noida', (28.5355, 77.3910, 'Noida')),
    ('gurgaon', (28.4595, 77.0266, 'Gurugram')),
    ('hyderabad', (17.3850, 78.4867, 'Hyderabad')),
    ('chennai', (13.0827, 80.2707, 'Chennai')),
    ('mysuru', (12.2958, 76.6394, 'Mysuru')),
    ('mysore', (12.2958, 76.6394, 'Mysuru')),
    ('jaipur', (26.9124, 75.7873, 'Jaipur')),
    ('kolkata', (22.5726, 88.3639, 'Kolkata')),
    ('surat', (21.1702, 72.8311, 'Surat')),
    ('nagpur', (21.1458, 79.0882, 'Nagpur')),
    ('indore', (22.7196, 75.8577, 'Indore')),
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 points."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def infer_coordinates_from_address(address: str, seed_id: int = 0) -> tuple[float, float, str]:
    """Infer deterministic coordinates + city from an Indian nursery address."""
    lower = (address or '').lower()
    for keyword, (lat, lng, city) in _CITY_COORDS:
        if keyword in lower:
            # Small deterministic offset so nurseries in the same hub remain distinguishable on the map
            jitter_lat = ((seed_id % 5) - 2) * 0.0045 if seed_id else 0.0
            jitter_lng = (((seed_id * 3) % 5) - 2) * 0.0045 if seed_id else 0.0
            return round(lat + jitter_lat, 6), round(lng + jitter_lng, 6), city
    # Fallback default: central Bengaluru botanical hub with slight offset
    offset = (seed_id % 7) * 0.006
    return round(12.9650 + offset, 6), round(77.5900 + offset, 6), 'Bengaluru'


def sync_gardener_location(gardener, latitude=None, longitude=None, city='', service_radius_km=None) -> GardenerLocation:
    """Create or update GardenerLocation from explicit GPS coords or inferred address."""
    existing = getattr(gardener, 'location', None)
    if latitude is not None and longitude is not None:
        lat = round(float(latitude), 6)
        lng = round(float(longitude), 6)
        resolved_city = city.strip()[:40] if city else (existing.city if existing else infer_coordinates_from_address(gardener.g_addrs, gardener.g_id)[2])
    else:
        lat, lng, resolved_city = infer_coordinates_from_address(gardener.g_addrs, gardener.g_id)
        if city:
            resolved_city = city.strip()[:40]

    radius = int(service_radius_km) if service_radius_km else (existing.service_radius_km if existing else 15)
    loc, _ = GardenerLocation.objects.update_or_create(
        gardener=gardener,
        defaults={
            'latitude': lat,
            'longitude': lng,
            'city': resolved_city,
            'service_radius_km': max(1, min(radius, 200)),
        },
    )
    return loc
