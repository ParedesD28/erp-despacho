"""Modo pruebas: esquema aislado y simulación de efectos externos."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import modo_pruebas


class ModoPruebasTests(unittest.TestCase):
    def test_inactivo_por_defecto(self):
        with patch.dict(os.environ, {"MODO_PRUEBAS": ""}, clear=False):
            self.assertFalse(modo_pruebas.activo())

    def test_esquema_no_puede_ser_public(self):
        with patch.dict(os.environ, {"MODO_PRUEBAS": "1", "DB_SCHEMA": "public"}):
            with self.assertRaises(RuntimeError):
                modo_pruebas.esquema()

    def test_esquema_por_defecto(self):
        with patch.dict(os.environ, {"MODO_PRUEBAS": "1", "DB_SCHEMA": ""}):
            self.assertEqual(modo_pruebas.esquema(), "pruebas_crm")
            self.assertEqual(modo_pruebas.search_path(), "pruebas_crm")
