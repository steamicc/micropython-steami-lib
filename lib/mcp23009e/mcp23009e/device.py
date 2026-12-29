from time import sleep_ms

from machine import Pin
from micropython import const

from mcp23009e.const import (
    MCP23009_DIR_INPUT,
    MCP23009_DIR_OUTPUT,
    MCP23009_LOGIC_HIGH,
    MCP23009_LOGIC_LOW,
    MCP23009_NO_PULLUP,
    MCP23009_POL_SAME,
    MCP23009Config,
)

# Registres MCP23009E
_MCP23009_IODIR = const(0x00)  # Registre de direction I/O (1=entrée, 0=sortie)
_MCP23009_IPOL = const(0x01)  # Registre de polarité d'entrée
_MCP23009_GPINTEN = const(0x02)  # Registre d'activation d'interruption
_MCP23009_DEFVAL = const(0x03)  # Valeur par défaut pour comparaison d'interruption
_MCP23009_INTCON = const(0x04)  # Registre de configuration d'interruption
_MCP23009_IOCON = const(0x05)  # Registre de configuration I/O
_MCP23009_GPPU = const(0x06)  # Registre de pull-up GPIO
_MCP23009_INTF = const(0x07)  # Registre de flag d'interruption
_MCP23009_INTCAP = const(0x08)  # Registre de capture d'interruption
_MCP23009_GPIO = const(0x09)  # Registre GPIO (lecture/écriture)
_MCP23009_OLAT = const(0x0A)  # Registre de latch de sortie


def _set_bit(reg, bit, value):
    """Modifie un bit spécifique dans un registre"""
    if value == 0:
        reg &= ~(1 << bit)
    else:
        reg |= 1 << bit
    return reg


# Lectures d'interruption en attente de transmission : file circulaire de
# _QUEUE_LEN enregistrements de _RECORD mots, plus un emplacement de rebut
# (indice _QUEUE_LEN) écrit quand la file est pleine
_QUEUE_LEN = 8
_RECORD = 5

# Délai avant une nouvelle lecture de l'interruption, après une erreur de bus
# dans l'IRQ logicielle (ms) : _RETRY_MS, puis deux fois plus à chaque échec,
# jusqu'à _RETRY_MAX_MS
_RETRY_MS = 10
_RETRY_MAX_MS = 1000


def _get_bit(reg, bit):
    """Lit un bit spécifique dans un registre"""
    return 1 if (reg & (1 << bit)) else 0


def _check_gpx(gpx):
    """Lève ValueError si le GPIO n'existe pas"""
    if not 0 <= gpx <= 7:
        raise ValueError("gpx must be 0 to 7")


class MCP23009E(object):
    def __init__(
        self, i2c: "I2C", address: int, reset_pin: "Pin", interrupt_pin: "Pin | None" = None
    ) -> None:
        """
        Initialise le driver MCP23009E

        Args:
            i2c: Instance I2C de MicroPython
            address: Adresse I2C du composant (par défaut 0x20)
            reset_pin: Pin de reset hardware (objet Pin)
            interrupt_pin: Pin d'interruption (optionnel, objet Pin)
        """

        self.i2c = i2c
        self.address = address
        self.reset_pin = reset_pin
        self.interrupt_pin = interrupt_pin

        # Stockage des callbacks d'interruption (8 GPIOs)
        self.events_change = [None] * 8
        self.events_fall = [None] * 8
        self.events_rise = [None] * 8

        # GPIO dont l'interruption est activée (un bit par GPIO), et dernier
        # niveau connu de chacun : celui du dernier événement transmis, ou
        # celui lu à l'activation
        self._enabled = 0
        self._levels = 0

        # Lectures d'interruption dont les événements restent à transmettre,
        # dans l'ordre : pour chacune, GPIO à transmettre depuis INTCAP, INTCAP,
        # GPIO à transmettre depuis GPIO, GPIO, et numéro d'enregistrement.
        # Indices de tête et de queue modulo 2 * _QUEUE_LEN. Tout est alloué
        # ici : le chemin d'interruption n'alloue rien.
        self._queue = [0] * (_RECORD * (_QUEUE_LEN + 1))
        self._head = 0
        self._tail = 0
        self._dispatching = False
        # 1 si une lecture n'a pas trouvé de place dans la file
        self._overflow = 0
        # Compteur des enregistrements de callbacks, et valeur de ce compteur
        # au dernier enregistrement de chaque GPIO : une lecture antérieure
        # n'appelle pas le nouveau callback
        self._generation = 0
        self._registered = [0] * 8
        # Callback de watch_changes(), GPIO qu'il suit, et valeur du compteur
        # à son enregistrement : une lecture antérieure ne lui est pas
        # transmise
        self._watch = None
        self._watched = 0
        self._watched_since = 0
        # True quand l'IRQ logicielle n'a pas pu lire l'interruption : un
        # minuteur la relit tant qu'aucune lecture n'a réussi. Un seul
        # minuteur logiciel (créé au premier échec), réarmé à chaque échec
        # avec un délai qui double : une seule chaîne de relectures
        self._irq_pending = False
        self._retry_timer = None
        self._retry_ms = _RETRY_MS

        # Configuration du pin de reset
        self.reset_pin.init(Pin.OUT)

        # Configuration du pin d'interruption si fourni
        if self.interrupt_pin is not None:
            self.interrupt_pin.init(Pin.IN)
            self.interrupt_pin.irq(trigger=Pin.IRQ_FALLING, handler=self._irq_handler)

        # Réinitialisation hardware
        self.reset()

    def reset(self) -> None:
        """
        Effectue un reset hardware du MCP23009E

        Le reset désactive l'interruption de tous les GPIO, retire le suivi
        de watch_changes() et arrête la relecture d'une interruption après
        une erreur de bus. Les callbacks du programme restent enregistrés
        dans le driver, mais ne sont plus appelés tant que leur GPIO n'est
        pas activé à nouveau : par un nouvel enregistrement, ou par
        watch_changes() (steami.Buttons remet ainsi le suivi du D-pad en
        place à son appel suivant, et les callbacks du programme sur ces
        GPIO sont alors appelés de nouveau, comme dans arduino-steami-lib).
        disable_interrupt() les efface.
        """
        self._enabled = 0
        self._watched = 0
        self._stop_retry()
        self.reset_pin.value(0)
        sleep_ms(5)
        self.reset_pin.value(1)
        sleep_ms(10)

    def power_off(self) -> None:
        """
        Maintient le MCP23009E en reset

        Les interruptions du composant sont désactivées et le suivi de
        watch_changes() retiré, comme par reset() : après power_on(), un GPIO
        n'est activé à nouveau que par un nouvel enregistrement ou par
        watch_changes(). Les callbacks du programme restent enregistrés dans
        le driver : quand steami.Buttons remet le suivi du D-pad en place,
        ceux de ces GPIO sont appelés de nouveau, comme dans
        arduino-steami-lib. disable_interrupt() les efface.
        """
        self._enabled = 0
        self._watched = 0
        self._stop_retry()
        self.reset_pin.value(0)

    def power_on(self) -> None:
        self.reset_pin.value(1)
        sleep_ms(10)

    def _soft_reset(self):
        """
        Réinitialise le composant avec les valeurs par défaut

        Les interruptions sont désactivées, comme par reset() : les
        callbacks du programme restent enregistrés et sont appelés de
        nouveau quand leur GPIO est activé à nouveau (par un enregistrement
        ou par watch_changes()) ; disable_interrupt() les efface.
        """
        self._enabled = 0
        self._watched = 0
        self._stop_retry()
        # Configuration par défaut : toutes les pins en entrée
        self._write_reg(_MCP23009_IODIR, 0xFF)
        # Désactiver les pull-ups
        self._write_reg(_MCP23009_GPPU, 0x00)
        # Configuration IOCON par défaut
        self._write_reg(_MCP23009_IOCON, 0x00)
        # Désactiver les interruptions
        self._write_reg(_MCP23009_GPINTEN, 0x00)

    def setup(
        self,
        gpx: int,
        direction: "Mcp23009Direction",
        pullup: "Mcp23009Pullup" = MCP23009_NO_PULLUP,
        polarity: "Mcp23009Polarity" = MCP23009_POL_SAME,
    ) -> None:
        """
        Configure un GPIO

        Args:
            gpx: Numéro de GPIO (0 à 7)
            direction: MCP_DIR_INPUT ou MCP_DIR_OUTPUT
            pullup: MCP_PULLUP ou MCP_NO_PULLUP (défaut: MCP_NO_PULLUP)
            polarity: MCP_POL_SAME ou MCP_POL_INVERTED (défaut: MCP_POL_SAME)

        Raises:
            ValueError: gpx n'est pas entre 0 et 7
        """
        _check_gpx(gpx)

        # Lire les registres actuels
        iodir = self._read_reg(_MCP23009_IODIR)
        gppu = self._read_reg(_MCP23009_GPPU)
        ipol = self._read_reg(_MCP23009_IPOL)

        # Modifier les bits appropriés
        iodir = _set_bit(iodir, gpx, direction)
        gppu = _set_bit(gppu, gpx, pullup)
        ipol = _set_bit(ipol, gpx, polarity)

        # Écrire les registres modifiés
        self._write_reg(_MCP23009_IODIR, iodir)
        self._write_reg(_MCP23009_GPPU, gppu)
        self._write_reg(_MCP23009_IPOL, ipol)

    def set_level(self, gpx: int, level: "Mcp23009Level") -> None:
        """
        Définit le niveau logique d'un GPIO configuré en sortie

        Args:
            gpx: Numéro de GPIO (0 à 7)
            level: MCP_LOGIC_LOW ou MCP_LOGIC_HIGH
        """
        if gpx > 7:
            return

        # Vérifier que le pin est configuré en sortie
        iodir = self._read_reg(_MCP23009_IODIR)
        if _get_bit(iodir, gpx) == MCP23009_DIR_INPUT:
            return  # Le pin est en entrée, on ne peut pas modifier son niveau

        # Partir de OLAT (les niveaux demandés) et non de GPIO (l'état des
        # broches) : une autre sortie à drain ouvert, relâchée mais tenue à 0
        # de l'extérieur, resterait sinon à 0.
        olat = self._read_reg(_MCP23009_OLAT)
        self._write_reg(_MCP23009_OLAT, _set_bit(olat, gpx, level))

    def get_level(self, gpx: int) -> "Mcp23009Level":
        """
        Lit le niveau logique d'un GPIO

        Pour une sortie, c'est le niveau demandé (OLAT) : à drain ouvert, une
        sortie relâchée mais tenue à 0 de l'extérieur se lit 0 dans
        get_gpio(), et toggle() la redemanderait à 1.

        Args:
            gpx: Numéro de GPIO (0 à 7)

        Returns:
            MCP_LOGIC_LOW ou MCP_LOGIC_HIGH
        """
        if gpx > 7:
            return MCP23009_LOGIC_LOW

        iodir = self._read_reg(_MCP23009_IODIR)
        output = _get_bit(iodir, gpx) == MCP23009_DIR_OUTPUT
        return _get_bit(self._read_reg(_MCP23009_OLAT if output else _MCP23009_GPIO), gpx)

    def _write_reg(self, register, value):
        """Écrit une valeur dans un registre"""
        self.i2c.writeto_mem(self.address, register, bytes([value]))

    def _read_reg(self, register):
        """Lit une valeur depuis un registre"""
        return self.i2c.readfrom_mem(self.address, register, 1)[0]

    # ===== Accesseurs pour les registres (comme dans le driver C++) =====

    def set_iodir(self, value: int) -> None:
        """Définit le registre IODIR (Input/Output Direction)"""
        self._write_reg(_MCP23009_IODIR, value)

    def get_iodir(self) -> int:
        """Lit le registre IODIR (Input/Output Direction)"""
        return self._read_reg(_MCP23009_IODIR)

    def set_ipol(self, value: int) -> None:
        """Définit le registre IPOL (Input Polarity)"""
        self._write_reg(_MCP23009_IPOL, value)

    def get_ipol(self) -> int:
        """Lit le registre IPOL (Input Polarity)"""
        return self._read_reg(_MCP23009_IPOL)

    def set_gpinten(self, value: int) -> None:
        """Définit le registre GPINTEN (GPIO Interrupt Enable)"""
        self._write_reg(_MCP23009_GPINTEN, value)

    def get_gpinten(self) -> int:
        """Lit le registre GPINTEN (GPIO Interrupt Enable)"""
        return self._read_reg(_MCP23009_GPINTEN)

    def set_defval(self, value: int) -> None:
        """Définit le registre DEFVAL (Default Value)"""
        self._write_reg(_MCP23009_DEFVAL, value)

    def get_defval(self) -> int:
        """Lit le registre DEFVAL (Default Value)"""
        return self._read_reg(_MCP23009_DEFVAL)

    def set_intcon(self, value: int) -> None:
        """Définit le registre INTCON (Interrupt Control)"""
        self._write_reg(_MCP23009_INTCON, value)

    def get_intcon(self) -> int:
        """Lit le registre INTCON (Interrupt Control)"""
        return self._read_reg(_MCP23009_INTCON)

    def set_iocon(self, config: "MCP23009Config | int") -> None:
        """
        Définit le registre IOCON (I/O Configuration)

        Args:
            config: Instance de MCP23009Config ou valeur entière
        """
        if isinstance(config, MCP23009Config):
            self._write_reg(_MCP23009_IOCON, config.get_register_value())
        else:
            self._write_reg(_MCP23009_IOCON, config)

    def get_iocon(self) -> "MCP23009Config":
        """
        Lit le registre IOCON (I/O Configuration)

        Returns:
            Instance de MCP23009Config
        """
        return MCP23009Config(self._read_reg(_MCP23009_IOCON))

    def set_gppu(self, value: int) -> None:
        """Définit le registre GPPU (GPIO Pull-Up)"""
        self._write_reg(_MCP23009_GPPU, value)

    def get_gppu(self) -> int:
        """Lit le registre GPPU (GPIO Pull-Up)"""
        return self._read_reg(_MCP23009_GPPU)

    def get_intf(self) -> int:
        """Lit le registre INTF (Interrupt Flag)"""
        return self._read_reg(_MCP23009_INTF)

    def get_intcap(self) -> int:
        """Lit le registre INTCAP (Interrupt Captured value)"""
        return self._read_reg(_MCP23009_INTCAP)

    def set_gpio(self, value: int) -> None:
        """Définit le registre GPIO"""
        self._write_reg(_MCP23009_GPIO, value)

    def get_gpio(self) -> int:
        """Lit le registre GPIO"""
        return self._read_reg(_MCP23009_GPIO)

    def set_olat(self, value: int) -> None:
        """Définit le registre OLAT (Output Latch)"""
        self._write_reg(_MCP23009_OLAT, value)

    def get_olat(self) -> int:
        """Lit le registre OLAT (Output Latch)"""
        return self._read_reg(_MCP23009_OLAT)

    # ===== Méthodes d'interruption =====

    def _enable_interrupt(self, gpx):
        """
        Active l'interruption pour un GPIO spécifique

        Le callback doit déjà être enregistré : une interruption qui arrive
        dès l'écriture de GPINTEN le trouve. Avant cette écriture,
        l'interruption en attente est lue et effacée, pour qu'un changement
        antérieur à l'enregistrement n'appelle pas le nouveau callback. Le
        niveau lu à ce moment devient le dernier niveau connu du GPIO, sans
        événement, et les événements de ce GPIO encore en file sont
        abandonnés. Les événements en attente des autres GPIO sont transmis
        à leurs callbacks, pas perdus.

        Sur une erreur de bus, gpx reste désactivé (retiré de _enabled, même
        s'il était activé avant) et l'OSError est levée, une fois transmis
        les événements des autres GPIO déjà lus : un niveau non lu
        deviendrait un faux événement. Un registre qui n'a pas pu être lu
        n'est pas écrit. Même sémantique que arduino-steami-lib, où
        l'enregistrement renvoie false au lieu de lever OSError.

        Args:
            gpx: Numéro de GPIO (0 à 7)

        Raises:
            OSError: erreur de bus (gpx reste désactivé), ou exception levée
                par un callback d'un autre GPIO dont l'événement en attente
                est transmis ici (gpx est alors activé)
        """
        error = None
        try:
            self._send_enable_interrupt(gpx)
        except OSError as exc:
            self._enabled &= ~(1 << gpx)
            error = exc
        # Puis transmettre les événements des autres GPIO ; l'erreur de bus
        # passe avant une exception levée par un callback
        try:
            self._dispatch_queued()
        finally:
            if error is not None:
                raise error

    def _send_enable_interrupt(self, gpx):
        """
        Écrit les registres qui activent l'interruption de gpx (voir
        _enable_interrupt())

        Args:
            gpx: Numéro de GPIO (0 à 7)
        """
        # MicroPython n'exécute les IRQ logicielles qu'aux sauts (if, boucle,
        # and, or, try) : il n'y en a aucun dans cette méthode. Chaque
        # lecture-modification-écriture de registre est donc atomique, et
        # une IRQ logicielle qui suit compare gpx avec le niveau lu ici et
        # transmet ses changements ultérieurs.
        # INTCON d'abord, bit à 0 = comparer avec l'état précédent : en mode
        # DEFVAL, activer GPINTEN déclencherait une interruption tout de suite
        self._write_reg(_MCP23009_INTCON, self._read_reg(_MCP23009_INTCON) & ~(1 << gpx))

        # Effacer l'interruption en attente. Pour un GPIO que suit déjà le
        # callback de watch_changes(), ses événements restent en file pour
        # lui ; sinon, sans événement de gpx, son niveau actuel devient son
        # dernier niveau connu
        self._read_interrupt((1 << gpx) & ~(self._watched & self._enabled))

        # Les lectures déjà en file, celle-ci comprise, ne transmettent plus
        # d'événement de gpx aux callbacks enregistrés ici
        self._generation += 1
        self._registered[gpx] = self._generation
        self._enabled |= 1 << gpx
        self._write_reg(_MCP23009_GPINTEN, self._read_reg(_MCP23009_GPINTEN) | (1 << gpx))

    def _send_disable_interrupt(self, gpx):
        """
        Désactive l'interruption pour un GPIO spécifique

        Les trois registres sont essayés même si l'un échoue, comme
        sendDisableInterrupt() dans arduino-steami-lib : un registre qui n'a
        pas pu être lu n'est pas écrit, et gpx ne transmet plus d'événement
        dans tous les cas.

        Args:
            gpx: Numéro de GPIO (0 à 7)

        Raises:
            OSError: la première erreur de bus, une fois les trois registres
                essayés
        """
        # Clear the gpx bit of GPINTEN, INTCON (previous state) and DEFVAL
        # (low). Each read-modify-write has no jump between its read and its
        # write, so a scheduled soft IRQ cannot run in between.
        mask = ~(1 << gpx)
        # No event of gpx from now on, even one found in GPIO.
        self._enabled &= mask
        errors = []
        try:
            self._write_reg(_MCP23009_GPINTEN, self._read_reg(_MCP23009_GPINTEN) & mask)
        except OSError as exc:
            errors.append(exc)
        try:
            self._write_reg(_MCP23009_INTCON, self._read_reg(_MCP23009_INTCON) & mask)
        except OSError as exc:
            errors.append(exc)
        try:
            self._write_reg(_MCP23009_DEFVAL, self._read_reg(_MCP23009_DEFVAL) & mask)
        except OSError as exc:
            errors.append(exc)
        if errors:
            raise errors[0]

    def interrupt_on_change(self, gpx: int, callback: "Mcp23009ChangeCallback") -> None:
        """
        Active et enregistre un callback pour les changements d'état d'un GPIO

        Args:
            gpx: Numéro de GPIO (0 à 7)
            callback: Fonction appelée lors d'un changement (reçoit en paramètre
                le niveau de l'événement : capturé dans INTCAP, ou lu dans
                GPIO pour un changement que le composant n'a pas signalé)

        Raises:
            ValueError: gpx n'est pas entre 0 et 7
            OSError: erreur de bus pendant l'enregistrement : gpx reste
                désactivé (même s'il était activé avant). L'OSError peut
                aussi venir d'un callback d'un autre GPIO, appelé ici pour
                son événement en attente : gpx est alors activé. watched()
                dit si un GPIO suivi par watch_changes() est activé ; pour
                un autre GPIO, enregistrer à nouveau suffit (sans événement)
        """
        _check_gpx(gpx)

        self.events_change[gpx] = callback
        self._enable_interrupt(gpx)

    def interrupt_on_falling(self, gpx: int, callback: "Mcp23009EdgeCallback") -> None:
        """
        Active et enregistre un callback pour les fronts descendants d'un GPIO

        Args:
            gpx: Numéro de GPIO (0 à 7)
            callback: Fonction appelée lors d'un front descendant (pas de paramètre)

        Raises:
            ValueError, OSError: comme interrupt_on_change()
        """
        _check_gpx(gpx)

        self.events_fall[gpx] = callback
        self._enable_interrupt(gpx)

    def interrupt_on_rising(self, gpx: int, callback: "Mcp23009EdgeCallback") -> None:
        """
        Active et enregistre un callback pour les fronts montants d'un GPIO

        Args:
            gpx: Numéro de GPIO (0 à 7)
            callback: Fonction appelée lors d'un front montant (pas de paramètre)

        Raises:
            ValueError, OSError: comme interrupt_on_change()
        """
        _check_gpx(gpx)

        self.events_rise[gpx] = callback
        self._enable_interrupt(gpx)

    # Deprecated: old spelling, kept for the whole 1.x series and removed in
    # 2.0.0. Same as arduino-steami-lib interruptOnRaising().
    interrupt_on_raising = interrupt_on_rising

    def disable_interrupt(self, gpx: int) -> None:
        """
        Désactive et désenregistre tous les callbacks pour un GPIO

        Un GPIO suivi par watch_changes() reste activé pour lui. Sur une
        erreur de bus, les trois registres (GPINTEN, INTCON, DEFVAL) sont
        quand même essayés, les callbacks sont effacés et gpx ne transmet
        plus d'événement, puis la première OSError est levée. Désactiver le
        dernier GPIO activé arrête la relecture d'une interruption après une
        erreur de bus.

        Args:
            gpx: Numéro de GPIO (0 à 7)

        Raises:
            OSError: erreur de bus sur l'un des trois registres
        """
        if gpx > 7:
            return

        try:
            # Un GPIO suivi par watch_changes() reste activé pour lui
            if not (self.watched() >> gpx) & 1:
                self._send_disable_interrupt(gpx)
        finally:
            # Effacer tous les callbacks pour ce GPIO, même sur une erreur de
            # bus : un enregistrement ultérieur ne les retrouve pas
            self.events_change[gpx] = None
            self.events_fall[gpx] = None
            self.events_rise[gpx] = None
            # Plus aucun GPIO activé : plus rien à relire
            if not self._enabled:
                self._stop_retry()

    def watch_changes(self, mask: int, callback: "Mcp23009WatchCallback | None") -> None:
        """
        Suit les GPIO de mask avec un callback que le programme ne remplace pas

        Pour une bibliothèque qui partage le composant avec le programme
        (Buttons suit ainsi le D-pad) : callback(gpx, level) reçoit les
        événements des GPIO de mask, comme interrupt_on_change(), après les
        callbacks du programme. Un enregistrement du programme sur l'un de
        ces GPIO ne le remplace pas et lui laisse l'événement en attente, et
        disable_interrupt() laisse le GPIO activé pour lui. Les GPIO de mask
        pas encore activés le sont comme par interrupt_on_change(). Un seul
        suivi par composant : un appel remplace le précédent, et None le
        retire (ses GPIO restent activés). reset(), power_off() et le reset
        logiciel le retirent.

        Un GPIO que le suivi active à nouveau (après reset(), power_off()
        ou une erreur de bus) appelle aussi les callbacks que le programme
        y a enregistrés et n'a pas effacés par disable_interrupt().

        Tous les GPIO de mask sont essayés, même si l'un échoue, comme
        watchChanges() dans arduino-steami-lib : une erreur sur un GPIO
        n'empêche pas d'activer les suivants. La première exception est
        levée à la fin.

        Args:
            mask: GPIO suivis (un bit par GPIO)
            callback: Fonction appelée à chaque changement, avec le GPIO et
                le niveau, ou None

        Raises:
            OSError: erreur de bus en activant un GPIO de mask (comme
                interrupt_on_change()), une fois tous les GPIO de mask
                essayés : watched() laisse de côté seulement les GPIO en
                erreur, et un nouvel appel les active. L'exception peut
                aussi venir d'un callback d'un autre GPIO, appelé pour son
                événement en attente
        """
        self._watch = callback
        self._watched = 0 if callback is None else mask
        # Les lectures déjà en file ne lui transmettent rien
        self._generation += 1
        self._watched_since = self._generation
        error = None
        for i in range(8):
            if (self._watched & ~self._enabled) >> i & 1:
                exc = self._try_enable_interrupt(i)
                if error is None:
                    error = exc
        if error is not None:
            raise error

    def _try_enable_interrupt(self, gpx):
        """
        Comme _enable_interrupt(), mais renvoie l'exception au lieu de la
        lever (None sans erreur), pour que watch_changes() essaie les GPIO
        suivants
        """
        try:
            self._enable_interrupt(gpx)
        except Exception as exc:
            return exc
        return None

    def watched(self) -> int:
        """GPIO que suit le callback de watch_changes() (un bit par GPIO), 0 sans suivi"""
        return self._watched & self._enabled

    def _irq_handler(self, pin):
        """
        Handler d'interruption appelé par MicroPython lors d'un événement IRQ
        Ce handler traite l'interruption comme interrupt_event()

        Une lecture qui échoue (erreur de bus) laisse l'interruption du
        composant en attente : INT reste à l'état actif et ne donne plus de
        front. L'erreur n'est pas levée, aucun événement n'est transmis, et
        un minuteur logiciel relit l'interruption _RETRY_MS ms plus tard,
        puis deux fois plus tard à chaque nouvel échec, jusqu'à
        _RETRY_MAX_MS, sans limite du nombre d'essais : la relecture finit
        par réussir quand le bus revient. Une lecture réussie remet le délai
        à _RETRY_MS. reset(), power_off() et disable_interrupt() du dernier
        GPIO activé arrêtent le minuteur. arduino-steami-lib n'a pas de
        minuteur : poll() relit à l'appel suivant.

        Une exception levée par un callback est levée à nouveau, sans
        relecture : la lecture a réussi.
        """
        self._irq_pending = True
        try:
            self._read_interrupt(0)
        except OSError:
            self._retry_later()
            return
        self._dispatch_queued()

    def _retry_later(self):
        """
        Relit l'interruption plus tard, depuis l'unique minuteur logiciel

        Réarmer le minuteur remplace l'échéance précédente : une seule
        chaîne de relectures, même après plusieurs échecs rapprochés. Le
        délai double à chaque appel, jusqu'à _RETRY_MAX_MS.
        """
        self._irq_pending = True
        if self.interrupt_pin is None:
            # Pas d'IRQ logicielle : la prochaine lecture du programme relit
            return
        from machine import Timer

        period = self._retry_ms
        if self._retry_timer is None:
            self._retry_timer = Timer(
                -1, mode=Timer.ONE_SHOT, period=period, callback=self._retry_irq
            )
        else:
            self._retry_timer.init(mode=Timer.ONE_SHOT, period=period, callback=self._retry_irq)
        self._retry_ms = min(2 * self._retry_ms, _RETRY_MAX_MS)

    def _retry_irq(self, timer):
        """Callback du minuteur : relit l'interruption, sauf si une lecture a réussi entre-temps"""
        if self._irq_pending:
            self._irq_handler(self.interrupt_pin)

    def _stop_retry(self):
        """Arrête la relecture de l'interruption et remet son délai à _RETRY_MS"""
        self._irq_pending = False
        self._retry_ms = _RETRY_MS
        if self._retry_timer is not None:
            self._retry_timer.deinit()

    def interrupt_event(self) -> None:
        """
        Traite les événements d'interruption du MCP23009E

        Lit INTF, INTCAP (le niveau de chaque GPIO au moment de
        l'interruption), puis GPIO. L'interruption est effacée quel que soit
        IOCON.INTCC. Pour chaque GPIO dont l'interruption est activée, le
        driver garde le dernier niveau connu et transmet, dans l'ordre :

        - le niveau capturé (INTCAP), si le GPIO est dans INTF et que ce
          niveau diffère du dernier connu ;
        - le niveau actuel (GPIO), s'il diffère encore du dernier connu.

        Un appui bref, relâché avant cette lecture, donne donc l'appui puis
        le relâchement. Tant qu'une interruption est en attente, le
        MCP23009 ne signale pas les changements des autres GPIO, et la
        lecture qui l'efface les prend comme nouvelle référence : la lecture
        de GPIO les retrouve et les transmet. Un niveau capturé égal au
        dernier connu (changement déjà transmis) n'est pas transmis deux
        fois.

        Les événements sont transmis dans l'ordre des lectures, un callback
        après l'autre. Une lecture faite pendant qu'un callback s'exécute
        (IRQ logicielle, ou callback qui enregistre une interruption) met
        ses événements en file : ils sont transmis après ceux des lectures
        précédentes. La file contient 8 lectures ; au-delà, les changements
        sont relus dans GPIO une fois la file vidée (les fronts
        intermédiaires sont alors perdus, le dernier niveau transmis reste
        juste). Si un callback lève une exception, les autres événements
        sont transmis quand même, puis la première exception est levée à
        nouveau. Si la relecture qui suit un débordement échoue, l'erreur
        n'est pas levée : la lecture suivante relit (et, avec un pin
        d'interruption, le minuteur de _irq_handler()).

        Limite : un appui et son relâchement survenus tous deux pendant
        qu'une interruption est en attente (entre la capture et cette
        lecture) s'annulent et restent invisibles.

        Raises:
            OSError: erreur de bus à la lecture (aucun événement transmis),
                ou exception levée par un callback
        """
        self._read_interrupt(0)
        self._dispatch_queued()

    def _read_interrupt(self, skip_mask):
        """
        Lit et efface l'interruption en attente, et met ses événements en file

        Args:
            skip_mask: masque des GPIO dont l'événement est ignoré ; leur
                niveau actuel devient leur dernier niveau connu
        """
        # Lire INTF, puis INTCAP (niveau des GPIO capturé au moment de
        # l'interruption), puis GPIO. Selon IOCON.INTCC, la lecture de
        # INTCAP ou celle de GPIO efface l'interruption : lire les deux
        # l'efface dans tous les cas. MicroPython n'exécute les IRQ
        # logicielles qu'aux sauts (if, boucle, and, or) : cette méthode
        # n'en a aucun, pour qu'une IRQ logicielle ne traite pas une seconde
        # fois l'événement lu ici, ne compare pas avec des niveaux périmés,
        # ni ne mette ses événements en file avant ceux-ci.
        intf = self._read_reg(_MCP23009_INTF)
        captured = self._read_reg(_MCP23009_INTCAP)
        gpio = self._read_reg(_MCP23009_GPIO)
        # L'interruption est effacée : l'IRQ logicielle n'a plus à la relire,
        # et la prochaine erreur de bus est relue après _RETRY_MS
        self._irq_pending = False
        self._retry_ms = _RETRY_MS

        enabled = self._enabled & ~skip_mask
        last = self._levels
        # GPIO dans INTF dont le niveau capturé diffère du dernier connu
        from_intcap = intf & enabled & (captured ^ last)
        # GPIO dont le niveau actuel diffère encore (après from_intcap) :
        # changements après la capture, ou que le composant n'a pas signalés
        from_gpio = enabled & (gpio ^ last ^ from_intcap)

        # File pleine (tail - head == _QUEUE_LEN) : full = 1, sinon 0, calculé
        # sans saut. Si elle est pleine, l'enregistrement va à l'emplacement
        # de rebut, et les GPIO activés gardent leur dernier niveau connu :
        # une nouvelle lecture, une fois la file vidée, retrouve leurs
        # changements dans GPIO.
        tail = self._tail
        full = ((tail - self._head) & (2 * _QUEUE_LEN - 1)) // _QUEUE_LEN
        kept = full - 1  # 0 si la file est pleine, -1 (tous les bits) sinon
        tracked = skip_mask | (enabled & kept)
        self._overflow |= full
        self._levels = (last & ~tracked) | (gpio & tracked)

        slot = _RECORD * ((tail % _QUEUE_LEN) * (1 - full) + _QUEUE_LEN * full)
        queue = self._queue
        queue[slot] = from_intcap
        queue[slot + 1] = captured
        queue[slot + 2] = from_gpio
        queue[slot + 3] = gpio
        queue[slot + 4] = self._generation
        self._tail = (tail + 1 - full) % (2 * _QUEUE_LEN)

    def _dispatch_queued(self):
        """
        Transmet aux callbacks les événements en file, dans l'ordre

        Un seul appel transmet à la fois : un appel fait pendant un callback
        (IRQ logicielle, ou callback qui enregistre une interruption) revient
        tout de suite, et ses événements sont transmis par l'appel en cours,
        après ceux qui les précèdent.

        Un callback qui lève une exception n'arrête pas la transmission :
        les événements restants, y compris ceux mis en file entre-temps,
        sont transmis, puis la première exception est levée à nouveau.
        """
        error = None
        while not self._dispatching and (self._head != self._tail or self._overflow):
            self._dispatching = True
            try:
                # Une IRQ logicielle a pu vider la file juste avant que
                # _dispatching ne passe à True
                head = self._head
                if head != self._tail:
                    queue = self._queue
                    slot = _RECORD * (head % _QUEUE_LEN)
                    from_intcap = queue[slot]
                    captured = queue[slot + 1]
                    from_gpio = queue[slot + 2]
                    gpio = queue[slot + 3]
                    generation = queue[slot + 4]
                    self._head = (head + 1) % (2 * _QUEUE_LEN)
                    # Les niveaux capturés précèdent les niveaux actuels
                    for i in range(8):
                        if (from_intcap >> i) & 1:
                            exc = self._dispatch_if_current(i, (captured >> i) & 1, generation)
                            if error is None:
                                error = exc
                    for i in range(8):
                        if (from_gpio >> i) & 1:
                            exc = self._dispatch_if_current(i, (gpio >> i) & 1, generation)
                            if error is None:
                                error = exc
                elif self._overflow:
                    # File vidée après un débordement : relire les
                    # changements qui n'y ont pas trouvé de place
                    self._overflow = 0
                    try:
                        self._read_interrupt(0)
                    except OSError:
                        # Erreur de bus : rien n'est levé (pas même hors
                        # de l'IRQ logicielle), le débordement reste
                        # noté pour la lecture suivante, et le minuteur
                        # relit
                        self._overflow = 1
                        self._retry_later()
                        break
            finally:
                self._dispatching = False
        if error is not None:
            raise error

    def _dispatch_if_current(self, i, level, generation):
        """
        Appelle les callbacks du GPIO i, sauf si son interruption a été
        désactivée, ou enregistrée à nouveau, après la lecture de l'événement,
        puis celui de watch_changes(), sauf s'il a été retiré, ou enregistré
        à nouveau, après cette lecture

        Returns:
            La première exception levée par un callback, ou None
        """
        error = None
        if (self._enabled >> i) & 1 and generation >= self._registered[i]:
            error = self._dispatch(i, level)
        watch = self._watch
        if (self.watched() >> i) & 1 and generation >= self._watched_since:
            try:
                watch(i, level)
            except Exception as exc:
                if error is None:
                    error = exc
        return error

    def _dispatch(self, i, level):
        """
        Appelle les callbacks du GPIO i pour un événement de niveau level

        Une exception levée par un callback n'empêche pas l'appel du suivant.

        Returns:
            La première exception levée par un callback, ou None
        """
        error = None
        callback = self.events_rise[i] if level == MCP23009_LOGIC_HIGH else self.events_fall[i]
        if callback is not None:
            try:
                callback()
            except Exception as exc:
                error = exc

        # Appeler le callback de changement avec le niveau
        callback = self.events_change[i]
        if callback is not None:
            try:
                callback(level)
            except Exception as exc:
                if error is None:
                    error = exc
        return error
