/* Selector de ubicación con Leaflet + OpenStreetMap (sin clave ni facturación).
   Búsqueda y dirección inversa con Nominatim (uso moderado: una búsqueda por pausa al escribir). */
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef, useState } from "react";

export interface PickedPlace {
  address: string;
  city: string;
  state: string;
  country_code: string;
  lat: number;
  lng: number;
  place_id: string | null;
}

interface NominatimAddress {
  city?: string;
  town?: string;
  village?: string;
  municipality?: string;
  county?: string;
  state?: string;
  country_code?: string;
}

interface NominatimItem {
  lat: string;
  lon: string;
  display_name: string;
  osm_type?: string;
  osm_id?: number;
  address?: NominatimAddress;
}

const NOMINATIM = "https://nominatim.openstreetmap.org";
const CARACAS: [number, number] = [10.4806, -66.9036];

function toPlace(item: NominatimItem, lat: number, lng: number): PickedPlace {
  const a = item.address ?? {};
  return {
    address: item.display_name,
    city: a.city ?? a.town ?? a.village ?? a.municipality ?? a.county ?? "",
    state: a.state ?? "",
    country_code: (a.country_code ?? "").toUpperCase(),
    lat,
    lng,
    place_id: item.osm_type && item.osm_id ? `${item.osm_type}/${item.osm_id}` : null,
  };
}

async function nominatim<T>(path: string, params: Record<string, string>, signal?: AbortSignal): Promise<T> {
  const query = new URLSearchParams({ format: "jsonv2", addressdetails: "1", "accept-language": "es", ...params });
  const response = await fetch(`${NOMINATIM}/${path}?${query}`, { signal });
  if (!response.ok) throw new Error("Búsqueda no disponible");
  return (await response.json()) as T;
}

const PIN = L.divIcon({
  className: "map-pin",
  html: '<span class="map-pin-dot"></span>',
  iconSize: [28, 36],
  iconAnchor: [14, 34],
});

interface Props {
  value: { lat: number | null; lng: number | null };
  onPick: (place: PickedPlace) => void;
}

export function LocationPicker({ value, onPick }: Props) {
  const mapBox = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerRef = useRef<L.Marker | null>(null);
  const pickRef = useRef(onPick);
  pickRef.current = onPick;

  const [text, setText] = useState("");
  const [results, setResults] = useState<NominatimItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  function place(lat: number, lng: number, zoom?: number) {
    const map = mapRef.current;
    if (!map) return;
    if (markerRef.current) markerRef.current.setLatLng([lat, lng]);
    else {
      const marker = L.marker([lat, lng], { icon: PIN, draggable: true }).addTo(map);
      marker.on("dragend", () => {
        const at = marker.getLatLng();
        void reverse(at.lat, at.lng);
      });
      markerRef.current = marker;
    }
    if (zoom) map.setView([lat, lng], zoom);
  }

  async function reverse(lat: number, lng: number) {
    place(lat, lng);
    try {
      const item = await nominatim<NominatimItem>("reverse", { lat: String(lat), lon: String(lng) });
      pickRef.current(toPlace(item, lat, lng));
      setProblem(null);
    } catch {
      // Sin dirección para ese punto: se guarda igual con las coordenadas.
      pickRef.current({ address: "", city: "", state: "", country_code: "", lat, lng, place_id: null });
    }
  }

  useEffect(() => {
    if (!mapBox.current || mapRef.current) return;
    const has = value.lat != null && value.lng != null;
    const map = L.map(mapBox.current).setView(has ? [value.lat as number, value.lng as number] : CARACAS, has ? 16 : 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on("click", (event: L.LeafletMouseEvent) => void reverse(event.latlng.lat, event.latlng.lng));
    mapRef.current = map;
    if (has) place(value.lat as number, value.lng as number);
    return () => {
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
    };
    // El mapa se crea una sola vez; lo demás lo hacen sus propios eventos.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Buscar al dejar de escribir (evita saturar el servicio gratuito).
  useEffect(() => {
    const q = text.trim();
    if (q.length < 3) {
      setResults([]);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearching(true);
      try {
        setResults(await nominatim<NominatimItem[]>("search", { q, limit: "5" }, controller.signal));
        setProblem(null);
      } catch (error) {
        if ((error as Error).name !== "AbortError") setProblem("No se pudo buscar ahora. Toca el mapa para marcar el punto.");
      } finally {
        setSearching(false);
      }
    }, 600);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [text]);

  function choose(item: NominatimItem) {
    const lat = Number(item.lat);
    const lng = Number(item.lon);
    place(lat, lng, 17);
    pickRef.current(toPlace(item, lat, lng));
    setText("");
    setResults([]);
  }

  return (
    <div className="map-picker">
      <div className="map-search">
        <input
          type="search"
          className="map-search-input"
          placeholder="Busca la dirección de tu negocio"
          aria-label="Buscar dirección"
          value={text}
          onChange={(e) => setText(e.target.value)}
          data-autofocus
        />
        {(results.length > 0 || searching) && (
          <ul className="map-results" role="listbox">
            {searching && results.length === 0 && <li className="map-result-empty">Buscando…</li>}
            {results.map((item) => (
              <li key={`${item.osm_type}${item.osm_id}`}>
                <button type="button" role="option" aria-selected="false" onClick={() => choose(item)}>
                  {item.display_name}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div ref={mapBox} className="map-canvas" role="application" aria-label="Mapa para ubicar tu negocio" />
      {problem && (
        <p className="field-error" role="alert">
          {problem}
        </p>
      )}
      <p className="muted map-hint">Busca la dirección o toca el mapa y arrastra el pin hasta el lugar exacto.</p>
    </div>
  );
}
