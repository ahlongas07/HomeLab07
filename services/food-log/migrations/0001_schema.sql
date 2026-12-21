-- Food log schema (Sprint 025). Text compares without accents or case.

CREATE TABLE alimento (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL,
    alias VARCHAR(500) NOT NULL DEFAULT '',
    estado ENUM('crudo', 'cocido', 'preparado') NULL,
    kcal DECIMAL(8, 2) NOT NULL,
    prot_g DECIMAL(8, 2) NOT NULL,
    carb_g DECIMAL(8, 2) NOT NULL,
    grasa_g DECIMAL(8, 2) NOT NULL,
    fibra_g DECIMAL(8, 2) NOT NULL,
    porcion_nombre VARCHAR(80) NULL,
    porcion_g DECIMAL(8, 2) NULL,
    fuente ENUM('base', 'etiqueta', 'propio', 'estimado') NOT NULL,
    referencia VARCHAR(300) NULL,
    semilla BOOLEAN NOT NULL DEFAULT FALSE,
    creado DATETIME NOT NULL,
    editado DATETIME NULL,
    UNIQUE KEY uq_alimento_nombre (nombre)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_uca1400_ai_ci;

-- Nutrients are those of the grams eaten; por_100g keeps the values they were
-- calculated from, so a correction of grams never uses a later food value.
CREATE TABLE entrada (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    fecha DATE NOT NULL,
    hora TIME NULL,
    hora_origen ENUM('indicada', 'hora_registro', 'sin_hora') NOT NULL,
    comida ENUM('pre-entreno', 'desayuno', 'media mañana', 'almuerzo', 'merienda', 'cena', 'otro') NOT NULL,
    alimento_id INT UNSIGNED NULL,
    nombre VARCHAR(120) NOT NULL,
    gramos DECIMAL(8, 2) NOT NULL,
    kcal DECIMAL(10, 2) NOT NULL,
    prot_g DECIMAL(10, 2) NOT NULL,
    carb_g DECIMAL(10, 2) NOT NULL,
    grasa_g DECIMAL(10, 2) NOT NULL,
    fibra_g DECIMAL(10, 2) NOT NULL,
    por_100g JSON NOT NULL,
    fuente ENUM('base', 'etiqueta', 'propio', 'estimado') NOT NULL,
    cantidad_confirmada BOOLEAN NOT NULL,
    texto_original VARCHAR(2000) NOT NULL,
    creado_por VARCHAR(80) NOT NULL,
    creado DATETIME NOT NULL,
    editado DATETIME NULL,
    borrado DATETIME NULL,
    KEY ix_entrada_fecha (fecha, borrado),
    CONSTRAINT fk_entrada_alimento FOREIGN KEY (alimento_id) REFERENCES alimento (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_uca1400_ai_ci;

-- abierto is set only when the owner opened the day; days also open by themselves.
CREATE TABLE dia (
    fecha DATE NOT NULL PRIMARY KEY,
    abierto DATETIME NULL,
    cerrado DATETIME NULL,
    peso_kg DECIMAL(6, 2) NULL,
    nota VARCHAR(2000) NULL,
    editado DATETIME NOT NULL
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_uca1400_ai_ci;

CREATE TABLE idempotencia (
    identidad VARCHAR(80) NOT NULL,
    clave VARCHAR(100) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    huella CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    respuesta JSON NULL,
    creado DATETIME NOT NULL,
    PRIMARY KEY (identidad, clave)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_uca1400_ai_ci;

CREATE TABLE auditoria (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    momento DATETIME NOT NULL,
    identidad VARCHAR(80) NOT NULL,
    accion VARCHAR(40) NOT NULL,
    entidad VARCHAR(20) NOT NULL,
    entidad_id VARCHAR(20) NOT NULL,
    antes JSON NULL,
    despues JSON NULL,
    KEY ix_auditoria_momento (momento)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_uca1400_ai_ci;
