from micropython import const

# Adresse I2C mise à jour pour 0x20
MCP23009_I2C_ADDR = const(0x20)

# Énumérations pour la configuration des GPIO
# Direction
MCP23009_DIR_OUTPUT = const(0)
MCP23009_DIR_INPUT = const(1)

# Pull-up
MCP23009_NO_PULLUP = const(0)
MCP23009_PULLUP = const(1)

# Polarité
MCP23009_POL_SAME = const(0)
MCP23009_POL_INVERTED = const(1)

# Niveau logique
MCP23009_LOGIC_LOW = const(0)
MCP23009_LOGIC_HIGH = const(1)

# GPIO mapping for the D-PAD
MCP23009_BTN_UP = const(7)
MCP23009_BTN_DOWN = const(5)
MCP23009_BTN_LEFT = const(6)
MCP23009_BTN_RIGHT = const(4)

# GPIO mapping for the croc connectors
MCP23009_GPIO1 = const(0)
MCP23009_GPIO2 = const(1)
MCP23009_GPIO3 = const(2)
MCP23009_GPIO4 = const(3)
MCP23009_GPIO5 = const(4)
MCP23009_GPIO6 = const(5)
MCP23009_GPIO7 = const(6)
MCP23009_GPIO8 = const(7)

MCP23009_GPIOS = (
    MCP23009_GPIO1,
    MCP23009_GPIO2,
    MCP23009_GPIO3,
    MCP23009_GPIO4,
    MCP23009_GPIO5,
    MCP23009_GPIO6,
    MCP23009_GPIO7,
    MCP23009_GPIO8,
)


class MCP23009Config:
    """
    Classe pour gérer le registre IOCON (I/O Configuration) du MCP23009E
    """

    def __init__(self, reg: int = 0x00) -> None:
        """
        Initialise la configuration IOCON

        Args:
            reg: Valeur initiale du registre (par défaut 0x00)
        """
        self.reg = reg & 0b00100111  # Masque pour ne garder que les bits valides

    # SEQOP - Sequential Operation
    def set_seqop(self) -> "MCP23009Config":
        """Active SEQOP : l'adresse du pointeur ne s'incrémente pas"""
        self.reg |= 0x20
        return self

    def clear_seqop(self) -> "MCP23009Config":
        """Désactive SEQOP : l'adresse du pointeur s'incrémente"""
        self.reg &= ~0x20
        return self

    def has_seqop(self) -> bool:
        """Vérifie si SEQOP est activé"""
        return (self.reg & 0x20) > 0

    # ODR - Open-Drain output
    def set_odr(self) -> "MCP23009Config":
        """Active ODR : sortie INT en drain ouvert"""
        self.reg |= 0x04
        return self

    def clear_odr(self) -> "MCP23009Config":
        """Désactive ODR : sortie INT en active driver"""
        self.reg &= ~0x04
        return self

    def has_odr(self) -> bool:
        """Vérifie si ODR est activé"""
        return (self.reg & 0x04) > 0

    # INTPOL - INT Polarity
    def set_intpol(self) -> "MCP23009Config":
        """Configure la polarité INT à Active-High"""
        self.reg |= 0x02
        return self

    def clear_intpol(self) -> "MCP23009Config":
        """Configure la polarité INT à Active-Low"""
        self.reg &= ~0x02
        return self

    def has_intpol(self) -> bool:
        """Vérifie si INTPOL est configuré à Active-High"""
        return (self.reg & 0x02) > 0

    # INTCC - Interrupt Clearing Control
    def set_intcc(self) -> "MCP23009Config":
        """Active INTCC : lecture de INTCAP efface l'interruption"""
        self.reg |= 0x01
        return self

    def clear_intcc(self) -> "MCP23009Config":
        """Désactive INTCC : lecture de GPIO efface l'interruption"""
        self.reg &= ~0x01
        return self

    def has_intcc(self) -> bool:
        """Vérifie si INTCC est activé"""
        return (self.reg & 0x01) > 0

    def get_register_value(self) -> int:
        """Retourne la valeur du registre"""
        return self.reg
