import { useRef, useState } from 'react'
import { useLanguage } from '../../contexts/LanguageContext'

const groups: { es: string; en: string; icons: [string, string, string][] }[] = [
  { es: 'Dinero e inversiones', en: 'Money and investing', icons: [
    ['📈', 'Inversiones bolsa rentabilidad', 'Investing stocks returns'],
    ['📉', 'Pérdidas mercado', 'Losses market'], ['💹', 'Mercados acciones', 'Markets stocks'],
    ['💰', 'Ahorros dinero', 'Savings money'], ['💵', 'Efectivo', 'Cash'],
    ['🏦', 'Banco', 'Bank'], ['💳', 'Tarjeta', 'Card'], ['🪙', 'Monedas', 'Coins'],
    ['💼', 'Trabajo negocios', 'Work business'], ['🧾', 'Recibos impuestos', 'Receipts taxes'],
    ['💸', 'Pagos', 'Payments'], ['⚖️', 'Balance', 'Balance'],
  ] },
  { es: 'Ocio y cultura', en: 'Leisure and culture', icons: [
    ['🎬', 'Cine películas', 'Cinema movies'], ['🍿', 'Cine palomitas', 'Cinema popcorn'],
    ['🎭', 'Teatro', 'Theatre'], ['🎟️', 'Entradas eventos', 'Tickets events'],
    ['🎮', 'Videojuegos', 'Gaming'], ['🎵', 'Música', 'Music'], ['🎧', 'Audio streaming', 'Audio streaming'],
    ['📺', 'Televisión streaming', 'Television streaming'], ['📚', 'Libros', 'Books'],
    ['🎨', 'Arte', 'Art'], ['📷', 'Fotografía', 'Photography'], ['🎉', 'Fiestas', 'Parties'],
  ] },
  { es: 'Comida y compras', en: 'Food and shopping', icons: [
    ['🛒', 'Mercado supermercado', 'Groceries supermarket'], ['🍽️', 'Restaurante comida', 'Restaurant food'],
    ['☕', 'Café', 'Coffee'], ['🍔', 'Comida rápida', 'Fast food'], ['🍕', 'Pizza', 'Pizza'],
    ['🥦', 'Verduras alimentos', 'Vegetables food'], ['🍺', 'Bebidas', 'Drinks'],
    ['🛍️', 'Compras', 'Shopping'], ['👕', 'Ropa', 'Clothes'], ['👟', 'Calzado', 'Shoes'],
    ['🎁', 'Regalos', 'Gifts'], ['📦', 'Otros paquetes', 'Other packages'],
  ] },
  { es: 'Hogar y transporte', en: 'Home and transport', icons: [
    ['🏠', 'Casa vivienda', 'Home housing'], ['🏢', 'Oficina edificio', 'Office building'],
    ['💡', 'Electricidad servicios', 'Electricity utilities'], ['💧', 'Agua', 'Water'],
    ['🔥', 'Gas', 'Gas'], ['📱', 'Celular teléfono', 'Mobile phone'], ['🌐', 'Internet', 'Internet'],
    ['🚗', 'Carro transporte', 'Car transport'], ['🚌', 'Bus transporte público', 'Bus transit'],
    ['🚕', 'Taxi viajes', 'Taxi rides'], ['⛽', 'Gasolina combustible', 'Fuel gas'],
    ['🚲', 'Bicicleta', 'Bicycle'], ['✈️', 'Vuelos viajes', 'Flights travel'], ['🏨', 'Hotel', 'Hotel'],
  ] },
  { es: 'Salud y otros', en: 'Health and more', icons: [
    ['💊', 'Farmacia medicamentos', 'Pharmacy medicine'], ['🏥', 'Hospital salud', 'Hospital health'],
    ['🩺', 'Médico', 'Doctor'], ['🦷', 'Dentista', 'Dentist'], ['🏋️', 'Gimnasio deporte', 'Gym sports'],
    ['🐾', 'Mascotas', 'Pets'], ['🎓', 'Educación', 'Education'], ['💻', 'Tecnología software', 'Technology software'],
    ['🛠️', 'Reparaciones', 'Repairs'], ['🌱', 'Naturaleza', 'Nature'], ['❤️', 'Salud bienestar', 'Health wellness'],
    ['↔️', 'Transferencias', 'Transfers'], ['⚡', 'Energía', 'Energy'],
  ] },
]

function normalize(value: string) {
  return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
}

export function CategoryIconPicker({ value, color, onChange, inline = false }: { value: string; color: string; onChange: (icon: string) => void; inline?: boolean }) {
  const { lang } = useLanguage()
  const [query, setQuery] = useState('')
  const details = useRef<HTMLDetailsElement>(null)
  const search = normalize(query.trim())
  return <details ref={details} className={inline ? 'cardinal-icon-picker cardinal-icon-picker-inline' : 'cardinal-icon-picker'}>
    <summary title={lang === 'es' ? 'Elegir icono' : 'Choose icon'}>
      <span>{value || '📦'}</span> {lang === 'es' ? 'Elegir icono' : 'Choose icon'} ▾
    </summary>
    <div className="cardinal-icon-picker-panel">
      <input value={query} onChange={e => setQuery(e.target.value)}
        placeholder={lang === 'es' ? 'Buscar cine, inversiones…' : 'Search cinema, investing…'}
        aria-label={lang === 'es' ? 'Buscar iconos' : 'Search icons'} />
      {groups.map(group => {
        const icons = group.icons.filter(([icon, es, en]) => !search || normalize(icon + ' ' + es + ' ' + en).includes(search))
        return icons.length > 0 && <section key={group.en}>
          <h4>{group[lang]}</h4>
          <div className="cardinal-icon-picker-grid">
            {icons.map(([icon, es, en]) => <button type="button" key={icon}
              title={lang === 'es' ? es : en} aria-label={lang === 'es' ? es : en}
              aria-pressed={value === icon}
              style={value === icon ? { borderColor: color } : undefined}
              onClick={() => {
                onChange(icon)
                setQuery('')
                if (details.current) details.current.open = false
              }}>{icon}</button>)}
          </div>
        </section>
      })}
      {search && !groups.some(group => group.icons.some(([icon, es, en]) => normalize(icon + ' ' + es + ' ' + en).includes(search))) &&
        <p>{lang === 'es' ? 'Sin resultados' : 'No results'}</p>}
    </div>
  </details>
}
