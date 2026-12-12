/**
 * Shared interactive map controller supporting Google Maps JS API
 * and Leaflet (CartoDB Voyager + OpenStreetMap fallback).
 */
class AnvayGardenersMap {
  constructor(containerId, options = {}) {
    this.container = document.getElementById(containerId);
    this.useGoogleMaps = Boolean(options.useGoogleMaps && window.google && window.google.maps);
    this.leafletMap = null;
    this.leafletLayer = null;
    this.leafletPins = {};
    this.gMap = null;
    this.gMarkers = [];
    this.gCircle = null;
    this.gUserMarker = null;
    this.gInfoWindow = null;

    if (!this.container) return;
    this._init();
  }

  _init() {
    if (this.useGoogleMaps) {
      this.gMap = new window.google.maps.Map(this.container, {
        center: { lat: 16.5, lng: 76.5 },
        zoom: 5,
      });
      this.gInfoWindow = new window.google.maps.InfoWindow();
      return;
    }

    if (window.L) {
      this.leafletMap = window.L.map(this.container, { scrollWheelZoom: true }).setView([16.5, 76.5], 5);

      const osmTiles = window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors',
      });
      const esriFallback = window.L.tileLayer(
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
        {
          maxZoom: 19,
          attribution: 'Tiles &copy; Esri &mdash; Source: Esri, OpenStreetMap contributors',
        }
      );

      let switchedFallback = false;
      osmTiles.on('tileerror', () => {
        if (!switchedFallback) {
          switchedFallback = true;
          this.leafletMap.removeLayer(osmTiles);
          esriFallback.addTo(this.leafletMap);
        }
      });

      osmTiles.addTo(this.leafletMap);
      this.leafletLayer = window.L.layerGroup().addTo(this.leafletMap);

      // Recompute tile viewport after page entrance transition finishes
      setTimeout(() => {
        if (this.leafletMap) this.leafletMap.invalidateSize();
      }, 420);
      return;
    }

    this.container.innerHTML =
      '<div class="p-4 text-center text-muted small">Map library is loading or offline — use the nursery cards to view addresses &amp; Google Maps directions.</div>';
  }

  _popupHtml(g) {
    const distLine =
      g.distance_km !== null && g.distance_km !== undefined
        ? `<div style="color:#1d573e;font-weight:700;margin-top:2px;">${g.distance_km} km away</div>`
        : '';
    const srvList =
      Array.isArray(g.services) && g.services.length
        ? `<div style="margin-top:4px;font-size:12px;"><strong>Services:</strong> ${g.services
            .map((s) => `${s.name} (₹${s.price})`)
            .join(', ')}</div>`
        : '';
    const dirUrl = `https://www.google.com/maps/search/?api=1&query=${g.latitude},${g.longitude}`;
    return `
      <div style="min-width:210px;font-family:sans-serif;">
        <div style="font-weight:700;font-size:14px;color:#0f2e22;">${g.business_name}</div>
        <div style="font-size:12px;color:#5a6d62;">${g.owner_name} &bull; ${g.city || g.address}</div>
        <div style="font-size:12px;margin-top:2px;">Products: <b>${g.product_count}</b> &bull; Services: <b>${g.service_count}</b></div>
        ${distLine}
        ${srvList}
        <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;">
          <a href="${g.catalog_url}" style="background:#1d573e;color:#fff;padding:4px 10px;border-radius:6px;text-decoration:none;font-size:12px;font-weight:600;">View Offerings</a>
          <a href="${dirUrl}" target="_blank" rel="noopener" style="background:#edf5f0;color:#1d573e;padding:4px 10px;border-radius:6px;text-decoration:none;font-size:12px;font-weight:600;">Directions</a>
        </div>
      </div>`;
  }

  _botanicalPinIcon() {
    return window.L.divIcon({
      className: 'anvay-map-pin-wrap',
      html: '<div style="width:32px;height:32px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:#1d573e;border:2.5px solid #ffffff;box-shadow:0 4px 10px rgba(15,46,34,0.35);display:flex;align-items:center;justify-content:center;"><span style="transform:rotate(45deg);color:#e6b85c;font-size:14px;font-weight:700;">✿</span></div>',
      iconSize: [32, 32],
      iconAnchor: [16, 32],
      popupAnchor: [0, -30],
    });
  }

  renderMarkers(gardeners, userCenter = null, radiusKm = null) {
    if (this.useGoogleMaps && this.gMap) {
      this.gMarkers.forEach((m) => m.marker.setMap(null));
      this.gMarkers = [];
      if (this.gUserMarker) { this.gUserMarker.setMap(null); this.gUserMarker = null; }
      if (this.gCircle) { this.gCircle.setMap(null); this.gCircle = null; }

      const bounds = new window.google.maps.LatLngBounds();
      if (userCenter) {
        this.gUserMarker = new window.google.maps.Marker({
          position: userCenter,
          map: this.gMap,
          title: 'Your Location',
          icon: 'https://maps.google.com/mapfiles/ms/icons/blue-dot.png',
        });
        bounds.extend(userCenter);
        if (radiusKm && !isNaN(radiusKm)) {
          this.gCircle = new window.google.maps.Circle({
            map: this.gMap,
            center: userCenter,
            radius: radiusKm * 1000,
            fillColor: '#52b788',
            fillOpacity: 0.14,
            strokeColor: '#1d573e',
            strokeWeight: 1.5,
          });
        }
      }
      gardeners.forEach((g) => {
        const pos = { lat: g.latitude, lng: g.longitude };
        const marker = new window.google.maps.Marker({
          position: pos,
          map: this.gMap,
          title: g.business_name,
          icon: 'https://maps.google.com/mapfiles/ms/icons/green-dot.png',
        });
        marker.addListener('click', () => {
          this.gInfoWindow.setContent(this._popupHtml(g));
          this.gInfoWindow.open(this.gMap, marker);
        });
        this.gMarkers.push({ g_id: g.g_id, marker, pos });
        bounds.extend(pos);
      });
      if (!bounds.isEmpty()) this.gMap.fitBounds(bounds);
      return;
    }

    if (this.leafletMap && this.leafletLayer) {
      this.leafletLayer.clearLayers();
      this.leafletPins = {};
      const coords = [];

      if (userCenter) {
        window.L.circleMarker([userCenter.lat, userCenter.lng], {
          radius: 9,
          color: '#0d6efd',
          fillColor: '#3b82f6',
          fillOpacity: 0.92,
          weight: 3,
        })
          .bindPopup('<strong>Your Selected Location</strong>')
          .addTo(this.leafletLayer);
        coords.push([userCenter.lat, userCenter.lng]);

        if (radiusKm && !isNaN(radiusKm)) {
          window.L.circle([userCenter.lat, userCenter.lng], {
            radius: radiusKm * 1000,
            color: '#1d573e',
            fillColor: '#52b788',
            fillOpacity: 0.12,
            weight: 1.5,
          }).addTo(this.leafletLayer);
        }
      }

      const pinIcon = this._botanicalPinIcon();
      gardeners.forEach((g) => {
        const pin = window.L.marker([g.latitude, g.longitude], { icon: pinIcon }).bindPopup(this._popupHtml(g));
        pin.addTo(this.leafletLayer);
        this.leafletPins[g.g_id] = pin;
        coords.push([g.latitude, g.longitude]);
      });

      if (coords.length === 1) {
        this.leafletMap.setView(coords[0], 12);
      } else if (coords.length > 1) {
        this.leafletMap.fitBounds(coords, { padding: [36, 36], maxZoom: 13 });
      }
      this.leafletMap.invalidateSize();
    }
  }

  focusGardener(g) {
    if (this.useGoogleMaps && this.gMap) {
      const found = this.gMarkers.find((item) => item.g_id === g.g_id);
      if (found) {
        this.gMap.panTo(found.pos);
        this.gMap.setZoom(13);
        this.gInfoWindow.setContent(this._popupHtml(g));
        this.gInfoWindow.open(this.gMap, found.marker);
      }
    } else if (this.leafletMap && this.leafletPins[g.g_id]) {
      this.leafletMap.setView([g.latitude, g.longitude], 13, { animate: true });
      this.leafletPins[g.g_id].openPopup();
    }
  }
}
window.AnvayGardenersMap = AnvayGardenersMap;
