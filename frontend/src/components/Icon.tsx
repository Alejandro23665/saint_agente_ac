import {
  Menu,
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  AtSign,
  BarChart3,
  Bell,
  BookOpen,
  Briefcase,
  Building2,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  Database,
  Eye,
  EyeOff,
  FileText,
  Filter,
  Globe,
  HeartPulse,
  HelpCircle,
  Home,
  Inbox,
  Info,
  Layers,
  Link2,
  Loader2,
  Lock,
  LogOut,
  Mail,
  MapPin,
  MessageSquare,
  MoreHorizontal,
  Package,
  PanelLeft,
  PanelRight,
  Paperclip,
  Pencil,
  Phone,
  Plus,
  QrCode,
  RefreshCw,
  Scissors,
  Search,
  Send,
  Settings,
  Shield,
  SlidersHorizontal,
  Smartphone,
  Sparkles,
  Store,
  Trash2,
  Upload,
  User,
  UserCheck,
  Users,
  Utensils,
  Wand2,
  Workflow,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

/**
 * Sistema unificado de iconografía de Saint basado en Lucide Icons.
 * Trazos uniformes outline (1.75px), geometría limpia y estética empresarial.
 */
const ICONS: Record<string, LucideIcon> = {
  // Navegación y estructura
  home: Home,
  chat: MessageSquare,
  inbox: Inbox,
  phone: Smartphone,
  phoneCall: Phone,
  menu: Menu,
  bot: Workflow,
  sliders: SlidersHorizontal,
  book: BookOpen,
  package: Package,
  database: Database,
  fileText: FileText,
  team: Users,
  user: User,
  userCheck: UserCheck,
  chart: BarChart3,
  activity: Activity,
  settings: Settings,
  building: Building2,
  layers: Layers,
  shield: Shield,
  instagram: AtSign,
  // Acciones y controles
  logout: LogOut,
  chevronDown: ChevronDown,
  chevronRight: ChevronRight,
  arrowLeft: ArrowLeft,
  panel: PanelLeft,
  panelRight: PanelRight,
  check: Check,
  checkCircle: CheckCircle2,
  eye: Eye,
  eyeOff: EyeOff,
  alert: AlertCircle,
  alertTriangle: AlertTriangle,
  info: Info,
  clock: Clock,
  calendar: Calendar,
  lock: Lock,
  more: MoreHorizontal,
  spinner: Loader2,
  plus: Plus,
  close: X,
  trash: Trash2,
  refresh: RefreshCw,
  copy: Copy,
  send: Send,
  upload: Upload,
  edit: Pencil,
  history: Clock,
  link: Link2,
  mail: Mail,
  search: Search,
  filter: Filter,
  mapPin: MapPin,
  globe: Globe,
  // Sectores (Onboarding)
  utensils: Utensils,
  store: Store,
  briefcase: Briefcase,
  scissors: Scissors,
  heartPulse: HeartPulse,
  // Copilot / Chatbot
  sparkles: Sparkles,
  qr: QrCode,
  wand: Wand2,
  paperclip: Paperclip,
  bell: Bell,
  help: HelpCircle,
};

export type IconName = keyof typeof ICONS;

export function Icon({
  name,
  size = 18,
  strokeWidth,
  className,
}: {
  name: IconName;
  size?: number;
  strokeWidth?: number;
  className?: string;
}) {
  const Component = ICONS[name] ?? AlertCircle;
  return (
    <Component
      aria-hidden="true"
      size={size}
      strokeWidth={strokeWidth ?? (name === "check" ? 2.4 : 1.75)}
      className={className}
    />
  );
}
