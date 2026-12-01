from PyQt5.uic import loadUiType

import configparser
import csv
import json
import math
import logging
import os
import re
import sys
import contextlib
from dataclasses import dataclass
from pathlib import Path

import ctypes
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
# import pyautogui
# import win32api, win32con
import types

from PyQt5.QtWidgets import *
from PyQt5.QtGui import *
from PyQt5.QtCore import *
from matplotlib import artist as art
from matplotlib import backend_tools
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import (
    FigureCanvasQTAgg as FigureCanvas,
    NavigationToolbar2QT as NavigationToolbar)
from PyQt5 import QtCore, QtWidgets, uic, QtSql, QtGui


BASE_DIR = Path(__file__).resolve().parent
INI_PATH = BASE_DIR / "pyXRF.ini"
DEFAULT_TUBE_ANODE = ""
DEFAULT_TUBE_MAXIMUM_ENERGY_KEV = 0.0
DEFAULT_TUBE_SPECTRUM_MODEL = "Kramers"
DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT = 0.5
DEFAULT_AUTO_SHIFT = 0.0
DEFAULT_LAST_SPECTRUM_DIRECTORY = ""
TUBE_SPECTRUM_MODELS = ("No Correction", "Kramers", "Modified Kramers", "ELIO")

ELIO_DEFAULTS = {
    "tube_anode": "Rh",
    "tube_current_ma": 1.0,
    "tube_window_material": "Be",
    "tube_window_thickness_um": 20.0,
    "filter_material": None,
    "filter_thickness_um": 0.0,
    "air_path_mm": 5.0,
    "working_distance_mm": 14.0,
    "incident_angle_deg": 45.0,
    "takeoff_angle_deg": 45.0,
    "detector_composition": "Si",
    "detector_window_material": "Be",
    "detector_window_thickness_um": 8.0,
    "silicon_detector_thickness_um": 500.0,
    "detector_area_mm2": 25.0,
    "detector_dead_layer_um": 0.0,
    "detector_noise_eV": 130.606,
    "detector_fano_factor": 0.122071,
    "pileup_factor": 2.8449e-09,
    "spectrometer_zero_keV": -0.2749,
    "spectrometer_gain_keV_ch": 0.0113,
    "maximum_escape_peaks": 4,
    "flux_photons_s": 9.45e6,
    "acquisition_time_s": 90.0,
    "secondary_excitation": False,
    "tertiary_excitation": False,
    "montecarlo_correction": False,
    # Legacy/internal defaults kept for compatibility with older ini files.
    "atmosphere": "air",
    "detector_type": "SDD",
    "sample_distance_mm": 14.0,
    "detector_resolution_eV": 130.606,
}

_ATTENUATION_MATERIALS = {
    "be": {"kind": "element", "symbol": "Be", "density": 1.848},
    "rh": {"kind": "element", "symbol": "Rh", "density": 12.41},
    "si": {"kind": "element", "symbol": "Si", "density": 2.3296},
    "air": {
        "kind": "mixture",
        "density": 0.001205,
        # Dry air by mass fraction, kept here in one place so the model is
        # reusable and easy to replace with tabulated compounds later.
        "components": {
            "N": 0.7551843700,
            "O": 0.2317851096,
            "Ar": 0.0128812418,
            "C": 0.0001492786,
        },
    },
}


@dataclass
class GlobalOptions:
    operator_name: str = ""
    fix_line_energy: bool = False
    fix_gaussian_width: bool = False
    fixed_gaussian_width: float = 0.1
    auto_shift: float = DEFAULT_AUTO_SHIFT
    tube_anode: str = DEFAULT_TUBE_ANODE
    tube_maximum_energy_kev: float = DEFAULT_TUBE_MAXIMUM_ENERGY_KEV
    tube_spectrum_model: str = DEFAULT_TUBE_SPECTRUM_MODEL
    tube_kramers_correction_exponent: float = DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT
    last_spectrum_directory: str = DEFAULT_LAST_SPECTRUM_DIRECTORY
    elio_tube_anode: str = ELIO_DEFAULTS["tube_anode"]
    elio_tube_current_ma: float = ELIO_DEFAULTS["tube_current_ma"]
    elio_tube_window_material: str = ELIO_DEFAULTS["tube_window_material"]
    elio_tube_window_thickness_um: float = ELIO_DEFAULTS["tube_window_thickness_um"]
    elio_filter_material: str = ELIO_DEFAULTS["filter_material"]
    elio_filter_thickness_um: float = ELIO_DEFAULTS["filter_thickness_um"]
    elio_air_path_mm: float = ELIO_DEFAULTS["air_path_mm"]
    elio_working_distance_mm: float = ELIO_DEFAULTS["working_distance_mm"]
    elio_incident_angle_deg: float = ELIO_DEFAULTS["incident_angle_deg"]
    elio_takeoff_angle_deg: float = ELIO_DEFAULTS["takeoff_angle_deg"]
    elio_detector_composition: str = ELIO_DEFAULTS["detector_composition"]
    elio_detector_window_material: str = ELIO_DEFAULTS["detector_window_material"]
    elio_detector_window_thickness_um: float = ELIO_DEFAULTS["detector_window_thickness_um"]
    elio_silicon_detector_thickness_um: float = ELIO_DEFAULTS["silicon_detector_thickness_um"]
    elio_detector_area_mm2: float = ELIO_DEFAULTS["detector_area_mm2"]
    elio_detector_dead_layer_um: float = ELIO_DEFAULTS["detector_dead_layer_um"]
    elio_detector_noise_eV: float = ELIO_DEFAULTS["detector_noise_eV"]
    elio_detector_fano_factor: float = ELIO_DEFAULTS["detector_fano_factor"]
    elio_pileup_factor: float = ELIO_DEFAULTS["pileup_factor"]
    elio_spectrometer_zero_keV: float = ELIO_DEFAULTS["spectrometer_zero_keV"]
    elio_spectrometer_gain_keV_ch: float = ELIO_DEFAULTS["spectrometer_gain_keV_ch"]
    elio_maximum_escape_peaks: int = ELIO_DEFAULTS["maximum_escape_peaks"]
    elio_flux_photons_s: float = ELIO_DEFAULTS["flux_photons_s"]
    elio_acquisition_time_s: float = ELIO_DEFAULTS["acquisition_time_s"]
    elio_secondary_excitation: bool = ELIO_DEFAULTS["secondary_excitation"]
    elio_tertiary_excitation: bool = ELIO_DEFAULTS["tertiary_excitation"]
    elio_montecarlo_correction: bool = ELIO_DEFAULTS["montecarlo_correction"]
    # Legacy compatibility fields.
    elio_atmosphere: str = ELIO_DEFAULTS["atmosphere"]
    elio_detector_type: str = ELIO_DEFAULTS["detector_type"]
    elio_sample_distance_mm: float = ELIO_DEFAULTS["sample_distance_mm"]
    elio_detector_resolution_eV: float = ELIO_DEFAULTS["detector_resolution_eV"]

    def _load_elio_fields(self, section):
        field_specs = (
            ("elio_tube_anode", ("ELIO tube anode",), "text", _normalize_tube_anode),
            ("elio_tube_current_ma", ("ELIO tube current mA",), "float", None),
            ("elio_tube_window_material", ("ELIO tube window material",), "text", None),
            ("elio_tube_window_thickness_um", ("ELIO tube window thickness um",), "float", None),
            ("elio_filter_material", ("ELIO filter material",), "filter", None),
            ("elio_filter_thickness_um", ("ELIO filter thickness um",), "float", None),
            ("elio_air_path_mm", ("ELIO air path mm",), "float", None),
            ("elio_working_distance_mm", ("ELIO working distance mm", "ELIO sample distance mm"), "float", None),
            ("elio_incident_angle_deg", ("ELIO incident angle deg",), "float", None),
            ("elio_takeoff_angle_deg", ("ELIO takeoff angle deg",), "float", None),
            ("elio_detector_composition", ("ELIO detector composition",), "text", None),
            ("elio_detector_window_material", ("ELIO detector window material",), "text", None),
            ("elio_detector_window_thickness_um", ("ELIO detector window thickness um",), "float", None),
            ("elio_silicon_detector_thickness_um", ("ELIO silicon detector thickness um",), "float", None),
            ("elio_detector_dead_layer_um", ("ELIO detector dead layer um",), "float", None),
            ("elio_detector_area_mm2", ("ELIO detector area mm2",), "float", None),
            ("elio_detector_noise_eV", ("ELIO detector noise eV", "ELIO detector resolution eV"), "float", None),
            ("elio_detector_fano_factor", ("ELIO detector Fano factor",), "float", None),
            ("elio_pileup_factor", ("ELIO pileup factor",), "float", None),
            ("elio_spectrometer_zero_keV", ("ELIO spectrometer zero keV",), "float", None),
            ("elio_spectrometer_gain_keV_ch", ("ELIO spectrometer gain keV/ch",), "float", None),
            ("elio_maximum_escape_peaks", ("ELIO maximum escape peaks",), "int", None),
            ("elio_flux_photons_s", ("ELIO flux photons/s",), "float", None),
            ("elio_acquisition_time_s", ("ELIO acquisition time s",), "float", None),
            ("elio_secondary_excitation", ("ELIO secondary excitation",), "bool", None),
            ("elio_tertiary_excitation", ("ELIO tertiary excitation",), "bool", None),
            ("elio_montecarlo_correction", ("ELIO MonteCarlo correction",), "bool", None),
            # Legacy compatibility fields.
            ("elio_atmosphere", ("ELIO atmosphere",), "text", None),
            ("elio_detector_type", ("ELIO detector type",), "text", None),
            ("elio_sample_distance_mm", ("ELIO sample distance mm",), "float", None),
            ("elio_detector_resolution_eV", ("ELIO detector resolution eV",), "float", None),
        )
        for attr_name, key_names, cast, normalizer in field_specs:
            raw_value = None
            for key_name in key_names:
                raw_value = _source_option_value(
                    section,
                    key_name,
                    key_name.replace(" ", ""),
                    key_name.lower().replace(" ", ""),
                )
                if raw_value is not None:
                    break
            if raw_value is None:
                continue
            if cast == "float":
                parsed = parse_float_text(raw_value)
                if parsed is not None:
                    setattr(self, attr_name, parsed)
            elif cast == "int":
                parsed = parse_float_text(raw_value)
                if parsed is not None:
                    setattr(self, attr_name, int(round(parsed)))
            elif cast == "bool":
                parsed = parse_bool_text(raw_value)
                if parsed is not None:
                    setattr(self, attr_name, parsed)
            elif cast == "filter":
                setattr(self, attr_name, _normalize_elio_filter_material(raw_value))
            else:
                text = "" if raw_value is None else str(raw_value).strip()
                if normalizer is not None:
                    setattr(self, attr_name, normalizer(text))
                else:
                    setattr(self, attr_name, text)

    def _load_last_spectrum_directory(self, path):
        raw_value = _read_current_ini_last_spectrum_directory(path)
        if raw_value:
            self.last_spectrum_directory = _existing_directory_or_empty(raw_value)
        else:
            self.last_spectrum_directory = ""

    def _write_elio_fields(self, config):
        config.update(_build_elio_option_values(self))

    @classmethod
    def load(cls, path: Path = INI_PATH) -> "GlobalOptions":
        options = cls()
        config = configparser.ConfigParser()
        if path.exists():
            try:
                config.read(path, encoding="utf-8")
                section = config["Options"]
                options.operator_name = section.get("OperatorName", "")
                options.fix_line_energy = section.getboolean("FixLineEnergy", fallback=False)
                options.fix_gaussian_width = section.getboolean("FixGaussianWidth", fallback=False)
                fixed_width_text = str(section.get("FixedGaussianWidth", "0.1")).strip().replace(",", ".")
                try:
                    options.fixed_gaussian_width = float(fixed_width_text)
                except Exception:
                    pass
                auto_shift_text = str(section.get("AutoShift", DEFAULT_AUTO_SHIFT)).strip().replace(",", ".")
                try:
                    options.auto_shift = float(auto_shift_text)
                except Exception:
                    pass
                options.tube_anode = _normalize_tube_anode(section.get("TubeAnode", DEFAULT_TUBE_ANODE))
                tube_energy_text = str(section.get("TubeMaximumEnergyKeV", DEFAULT_TUBE_MAXIMUM_ENERGY_KEV)).strip().replace(",", ".")
                try:
                    options.tube_maximum_energy_kev = float(tube_energy_text)
                except Exception:
                    pass
                options.tube_spectrum_model = _normalize_tube_spectrum_model(section.get("TubeSpectrumModel", DEFAULT_TUBE_SPECTRUM_MODEL))
                exponent_text = str(section.get("TubeKramersCorrectionExponent", DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT)).strip().replace(",", ".")
                try:
                    options.tube_kramers_correction_exponent = float(exponent_text)
                except Exception:
                    pass
                options._load_elio_fields(section)
                options._load_last_spectrum_directory(path)
            except Exception:
                return options
        else:
            options.save(path)
        return options

    def save(self, path: Path = INI_PATH) -> Path:
        config = configparser.ConfigParser()
        config.optionxform = str
        last_spectrum_directory = _get_last_spectrum_directory_state(self)
        if not last_spectrum_directory:
            last_spectrum_directory = _read_current_ini_last_spectrum_directory(path)
        if last_spectrum_directory:
            self.last_spectrum_directory = last_spectrum_directory
            self._last_spectrum_directory = last_spectrum_directory
        config["Options"] = {
            "OperatorName": self.operator_name,
            "FixLineEnergy": str(bool(self.fix_line_energy)),
            "FixGaussianWidth": str(bool(self.fix_gaussian_width)),
            "FixedGaussianWidth": f"{float(self.fixed_gaussian_width):.12g}",
            "AutoShift": f"{float(self.auto_shift):.12g}",
            "TubeAnode": self.tube_anode,
            "TubeMaximumEnergyKeV": f"{float(self.tube_maximum_energy_kev):.12g}",
            "TubeSpectrumModel": _normalize_tube_spectrum_model(self.tube_spectrum_model),
            "TubeKramersCorrectionExponent": f"{float(self.tube_kramers_correction_exponent):.12g}",
        }
        self._write_elio_fields(config["Options"])
        config["Options"]["Last spectrum directory"] = _normalize_directory_text(last_spectrum_directory)
        with path.open("w", encoding="utf-8") as fp:
            config.write(fp)
        return path


@dataclass
class ViewPreferences:
    grid_x: bool = False
    grid_y: bool = False
    scale: str = "Linear"

    @classmethod
    def load(cls, path: Path = INI_PATH) -> "ViewPreferences":
        prefs = cls()
        config = configparser.ConfigParser()
        if not path.exists():
            return prefs
        try:
            config.read(path, encoding="utf-8")
            section = config["View"] if "View" in config else {}
            grid_x_value = str(section.get("GridX", "False")).strip().lower()
            grid_y_value = str(section.get("GridY", "False")).strip().lower()
            scale_value = str(section.get("Scale", "Linear")).strip().title()
            prefs.grid_x = grid_x_value in {"1", "true", "yes", "on"}
            prefs.grid_y = grid_y_value in {"1", "true", "yes", "on"}
            prefs.scale = scale_value if scale_value in {"Linear", "Sqrt", "Log"} else "Linear"
        except Exception:
            return cls()
        return prefs


def _normalize_tube_anode(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return DEFAULT_TUBE_ANODE
    if len(text) == 1:
        return text.upper()
    return text[:1].upper() + text[1:].lower()


def _normalize_tube_spectrum_model(value):
    text = "" if value is None else str(value).strip().lower().replace("_", "-")
    if text in {"no correction", "nocorrection", "no-correction", "flat", "constant"}:
        return "No Correction"
    if text in {"kramers", "legacy"}:
        return "Kramers"
    if text in {"modified kramers", "modified-kramers", "kramers-corrected", "corrected", "kramerscorrected"}:
        return "Modified Kramers"
    if text == "elio":
        return "ELIO"
    return "No Correction"


def _source_option_value(source_options, *names, default=None):
    if source_options is None:
        return default
    if isinstance(source_options, dict):
        for name in names:
            if name in source_options:
                return source_options[name]
    if hasattr(source_options, "get"):
        for name in names:
            try:
                value = source_options.get(name)
            except Exception:
                value = None
            if value is not None:
                return value
    for name in names:
        if hasattr(source_options, name):
            return getattr(source_options, name)
    return default


def _normalize_elio_filter_material(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered in {"none", "no", "nofilter", "no filter", "null"}:
        return None
    return text


def get_elio_parameters(source_options=None):
    params = dict(ELIO_DEFAULTS)
    mapping = {
        "tube_anode": ("elio_tube_anode", "ELIO tube anode"),
        "tube_current_ma": ("elio_tube_current_ma", "ELIO tube current mA"),
        "tube_window_material": ("elio_tube_window_material", "ELIO tube window material"),
        "tube_window_thickness_um": ("elio_tube_window_thickness_um", "ELIO tube window thickness um"),
        "filter_material": ("elio_filter_material", "ELIO filter material"),
        "filter_thickness_um": ("elio_filter_thickness_um", "ELIO filter thickness um"),
        "air_path_mm": ("elio_air_path_mm", "ELIO air path mm"),
        "working_distance_mm": ("elio_working_distance_mm", "ELIO working distance mm", "elio_sample_distance_mm", "ELIO sample distance mm"),
        "incident_angle_deg": ("elio_incident_angle_deg", "ELIO incident angle deg"),
        "takeoff_angle_deg": ("elio_takeoff_angle_deg", "ELIO takeoff angle deg"),
        "detector_composition": ("elio_detector_composition", "ELIO detector composition"),
        "detector_window_material": ("elio_detector_window_material", "ELIO detector window material"),
        "detector_window_thickness_um": ("elio_detector_window_thickness_um", "ELIO detector window thickness um"),
        "silicon_detector_thickness_um": ("elio_silicon_detector_thickness_um", "ELIO silicon detector thickness um"),
        "detector_dead_layer_um": ("elio_detector_dead_layer_um", "ELIO detector dead layer um"),
        "detector_area_mm2": ("elio_detector_area_mm2", "ELIO detector area mm2"),
        "detector_noise_eV": ("elio_detector_noise_eV", "ELIO detector noise eV", "elio_detector_resolution_eV", "ELIO detector resolution eV"),
        "detector_fano_factor": ("elio_detector_fano_factor", "ELIO detector Fano factor"),
        "pileup_factor": ("elio_pileup_factor", "ELIO pileup factor"),
        "spectrometer_zero_keV": ("elio_spectrometer_zero_keV", "ELIO spectrometer zero keV"),
        "spectrometer_gain_keV_ch": ("elio_spectrometer_gain_keV_ch", "ELIO spectrometer gain keV/ch"),
        "maximum_escape_peaks": ("elio_maximum_escape_peaks", "ELIO maximum escape peaks"),
        "flux_photons_s": ("elio_flux_photons_s", "ELIO flux photons/s"),
        "acquisition_time_s": ("elio_acquisition_time_s", "ELIO acquisition time s"),
        "secondary_excitation": ("elio_secondary_excitation", "ELIO secondary excitation"),
        "tertiary_excitation": ("elio_tertiary_excitation", "ELIO tertiary excitation"),
        "montecarlo_correction": ("elio_montecarlo_correction", "ELIO MonteCarlo correction"),
    }

    for key, names in mapping.items():
        value = _source_option_value(source_options, *names, default=params[key])
        if key in {"tube_anode", "tube_window_material", "detector_composition", "detector_window_material"}:
            params[key] = "" if value is None else str(value).strip()
        elif key == "filter_material":
            params[key] = _normalize_elio_filter_material(value)
        elif key in {"secondary_excitation", "tertiary_excitation", "montecarlo_correction"}:
            parsed = parse_bool_text(value)
            if parsed is not None:
                params[key] = parsed
        elif key == "maximum_escape_peaks":
            parsed = parse_float_text(value)
            if parsed is not None:
                params[key] = int(round(parsed))
        else:
            parsed = parse_float_text(value)
            if parsed is not None:
                params[key] = parsed

    params["tube_anode"] = _normalize_tube_anode(params["tube_anode"])
    params["tube_window_material"] = params["tube_window_material"] or ELIO_DEFAULTS["tube_window_material"]
    params["working_distance_mm"] = float(params["working_distance_mm"])
    params["sample_distance_mm"] = float(params["working_distance_mm"])
    params["detector_composition"] = str(params["detector_composition"] or ELIO_DEFAULTS["detector_composition"]).strip()
    params["detector_window_material"] = params["detector_window_material"] or ELIO_DEFAULTS["detector_window_material"]
    params["atmosphere"] = str(ELIO_DEFAULTS["atmosphere"]).strip().lower()
    params["detector_type"] = str(ELIO_DEFAULTS["detector_type"]).strip()
    params["detector_resolution_eV"] = float(params["detector_noise_eV"])
    return params


def _xraylib_mass_attenuation_coefficient(material, energy_keV, xrl=None):
    if xrl is None:
        xrl, _exc = load_xraylib()
    if xrl is None:
        return None
    energy = parse_float_text(energy_keV)
    if energy is None or not np.isfinite(energy) or energy <= 0:
        return None
    material_key = "" if material is None else str(material).strip().lower()
    spec = _ATTENUATION_MATERIALS.get(material_key)
    if spec is None:
        return None
    try:
        if spec["kind"] == "element":
            z = _xraylib_atomic_number(xrl, spec["symbol"])
            if z <= 0:
                return None
            return float(xrl.CS_Total(z, float(energy)))
        if spec["kind"] == "mixture":
            total = 0.0
            for symbol, fraction in spec.get("components", {}).items():
                z = _xraylib_atomic_number(xrl, symbol)
                if z <= 0:
                    return None
                total += float(fraction) * float(xrl.CS_Total(z, float(energy)))
            return total
    except Exception:
        return None
    return None


def attenuation(material, thickness_um, energy_keV):
    """Return the transmission factor exp(-mu(E) * rho * thickness).

    The function is intentionally reusable: it only depends on the material
    identifier, the physical thickness in micrometres, and the energy in keV.
    If xraylib or the tabulated material data are unavailable, it falls back to
    a neutral transmission of 1.0 so callers can remain robust.
    """
    thickness = parse_float_text(thickness_um)
    if thickness is None or thickness <= 0:
        energy = np.asarray(energy_keV, dtype=float)
        return np.ones_like(energy, dtype=float) if energy.ndim else 1.0

    energy = np.asarray(energy_keV, dtype=float)
    if energy.size == 0:
        return np.array([], dtype=float)

    xrl, _exc = load_xraylib()
    if xrl is None:
        return np.ones_like(energy, dtype=float)
    material_key = "" if material is None else str(material).strip().lower()
    spec = _ATTENUATION_MATERIALS.get(material_key)
    if spec is None:
        return np.ones_like(energy, dtype=float)

    mu_rho = np.vectorize(lambda value: _xraylib_mass_attenuation_coefficient(material_key, value, xrl), otypes=[float])(energy)
    if np.all(~np.isfinite(mu_rho)):
        return np.ones_like(energy, dtype=float)

    mu_rho = np.where(np.isfinite(mu_rho), mu_rho, 0.0)
    density = float(spec.get("density", 0.0))
    thickness_cm = thickness * 1.0e-4
    transmission = np.exp(-mu_rho * density * thickness_cm)
    if transmission.ndim == 0:
        return float(transmission)
    return transmission


def _elio_instrument_transmission(energy_keV, source_options=None):
    params = get_elio_parameters(source_options)
    energy = np.asarray(energy_keV, dtype=float)
    if energy.size == 0:
        return np.array([], dtype=float)

    incident_angle_rad = math.radians(float(params["incident_angle_deg"]))
    takeoff_angle_rad = math.radians(float(params["takeoff_angle_deg"]))
    geometry_factor = 0.5 * (1.0 / max(math.sin(incident_angle_rad), 1.0e-9) + 1.0 / max(math.sin(takeoff_angle_rad), 1.0e-9))
    tube_window = attenuation(params["tube_window_material"], float(params["tube_window_thickness_um"]) * geometry_factor, energy)
    filter_material = params.get("filter_material")
    if filter_material:
        filter_transmission = attenuation(filter_material, float(params["filter_thickness_um"]) * geometry_factor, energy)
    else:
        filter_transmission = np.ones_like(energy, dtype=float)
    air_material = params.get("atmosphere", "air") or "air"
    air_path_um = float(params["air_path_mm"]) * 1000.0
    air_transmission = attenuation(air_material, air_path_um * geometry_factor, energy)
    return tube_window * filter_transmission * air_transmission


def _elio_detector_efficiency(energy_keV, source_options=None):
    energy = np.asarray(energy_keV, dtype=float)
    scalar_input = energy.ndim == 0
    if energy.size == 0:
        return np.array([], dtype=float)
    params = get_elio_parameters(source_options)
    window = attenuation(params["detector_window_material"], params["detector_window_thickness_um"], energy)
    detector_material = params.get("detector_composition", ELIO_DEFAULTS["detector_composition"])
    dead_layer = attenuation(detector_material, params["detector_dead_layer_um"], energy)
    transmission_active_layer = attenuation(detector_material, params["silicon_detector_thickness_um"], energy)
    efficiency = window * dead_layer * (1.0 - transmission_active_layer)
    detector_area_scale = float(params["detector_area_mm2"]) / float(ELIO_DEFAULTS["detector_area_mm2"])
    efficiency = efficiency * detector_area_scale
    if float(params["detector_noise_eV"]) != float(ELIO_DEFAULTS["detector_noise_eV"]):
        # Resolution is a stored instrumental parameter; it is not yet folded into
        # the simplified efficiency model beyond being saved/loaded from pyXRF.ini.
        pass
    if scalar_input:
        return float(efficiency)
    return efficiency


def load_app_preferences(path: Path = INI_PATH):
    existed = path.exists()
    options = GlobalOptions.load(path)
    view = ViewPreferences.load(path)
    if not existed:
        save_app_preferences(options, view, path)
    return options, view


def save_app_preferences(options, view, path: Path = INI_PATH):
    config = configparser.ConfigParser()
    config.optionxform = str
    last_spectrum_directory = _get_last_spectrum_directory_state(options)
    if not last_spectrum_directory:
        last_spectrum_directory = _read_current_ini_last_spectrum_directory(path)
    if last_spectrum_directory:
        set_last_spectrum_directory(options, last_spectrum_directory)
    config["View"] = {
        "GridX": str(bool(getattr(view, "grid_x", False))),
        "GridY": str(bool(getattr(view, "grid_y", False))),
        "Scale": str(getattr(view, "scale", "Linear")) if str(getattr(view, "scale", "Linear")) in {"Linear", "Sqrt", "Log"} else "Linear",
    }
    config["Options"] = {
        "OperatorName": getattr(options, "operator_name", ""),
        "FixLineEnergy": str(bool(getattr(options, "fix_line_energy", False))),
        "FixGaussianWidth": str(bool(getattr(options, "fix_gaussian_width", False))),
        "FixedGaussianWidth": f"{float(getattr(options, 'fixed_gaussian_width', 0.1)):.12g}",
        "AutoShift": f"{float(getattr(options, 'auto_shift', DEFAULT_AUTO_SHIFT)):.12g}",
        "TubeAnode": _normalize_tube_anode(getattr(options, "tube_anode", DEFAULT_TUBE_ANODE)),
        "TubeMaximumEnergyKeV": f"{float(getattr(options, 'tube_maximum_energy_kev', DEFAULT_TUBE_MAXIMUM_ENERGY_KEV)):.12g}",
        "TubeSpectrumModel": _normalize_tube_spectrum_model(getattr(options, "tube_spectrum_model", DEFAULT_TUBE_SPECTRUM_MODEL)),
        "TubeKramersCorrectionExponent": f"{float(getattr(options, 'tube_kramers_correction_exponent', DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT)):.12g}",
    }
    config["Options"].update(_build_elio_option_values(options))
    config["Options"]["Last spectrum directory"] = _normalize_directory_text(last_spectrum_directory)
    with path.open("w", encoding="utf-8") as fp:
        config.write(fp)
    return path





@dataclass
class TemplateRow:
    energy: float
    label_for_plot: str = ""
    label_for_table: str = ""
    fit_energy: str = ""
    area: str = ""
    height: str = ""
    gaussian_width: str = ""
    marker_line: object = None
    label_artist: object = None
    identified: bool = False
    spectrum_line: object = None

    @property
    def artist(self):
        return self.marker_line

    @artist.setter
    def artist(self, value):
        self.marker_line = value

    @property
    def label(self):
        return self.label_for_table

    @label.setter
    def label(self, value):
        self.label_for_table = value

    def set_label(self, label_for_plot="", label_for_table=""):
        self.label_for_plot = label_for_plot
        self.label_for_table = label_for_table

    @property
    def intensity(self):
        return self.area

    @intensity.setter
    def intensity(self, value):
        self.area = value

    def gaussian_width_value(self, default=None):
        value = parse_float_text(self.gaussian_width)
        if value is not None:
            return float(value)
        if default is None:
            return None
        default_value = parse_float_text(default)
        if default_value is None:
            return None
        return float(default_value)

    @property
    def width(self):
        return self.gaussian_width

    @width.setter
    def width(self, value):
        self.gaussian_width = value

    def width_value(self, default=None):
        return self.gaussian_width_value(default)


@dataclass
class SpectrumRecord:
    spectrum_id: str
    file_path: str
    display_name: str
    x_data: np.ndarray
    y_linear: np.ndarray
    y_display: np.ndarray
    line_artist: object = None
    color: str = "black"
    visible: bool = True
    selected: bool = False
    source_kind: str = "file"
    metadata: dict = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


def apply_system_font(app):
    import sys

    families = QFontDatabase().families()
    preferred = []
    if sys.platform.startswith("win"):
        preferred = ["Segoe UI"]
    elif sys.platform == "darwin":
        preferred = [".AppleSystemUIFont", "San Francisco", "Helvetica Neue"]
    else:
        preferred = ["Noto Sans", "DejaVu Sans"]

    for family in preferred:
        if family in families:
            font = QFont(family)
            size = font.pointSize()
            if size > 0:
                font.setPointSize(max(1, size - 1))
            app.setFont(font)
            break


def center_on_primary_screen(widget, app):
    screen = app.primaryScreen()
    if screen is None:
        return
    center = screen.availableGeometry().center()
    widget.move(center.x() - widget.width() // 2, center.y() - widget.height() // 2)


def set_toolbar_message(toolbar, text, status_bar=None):
    try:
        if status_bar is not None:
            status_bar.showMessage(text)
        if hasattr(toolbar, "locLabel"):
            toolbar.locLabel.setText(text)
        message = getattr(toolbar, "message", None)
        if hasattr(message, "emit"):
            message.emit(text)
        elif callable(message):
            message(text)
    except Exception:
        pass


def parse_spt_float(token):
    token = token.strip()
    if not token:
        raise ValueError("Empty numeric token")
    return float(token.replace(",", "."))


def parse_float_text(value):
    text = "" if value is None else str(value).strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_bool_text(value):
    text = "" if value is None else str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return None


def format_template_value(value):
    if value is None:
        return ""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return ""
        parsed = parse_float_text(text)
        if parsed is None:
            return text
        value = parsed
    try:
        numeric_types = (int, float)
        if np is not None:
            numeric_types = numeric_types + (np.integer, np.floating)
        if isinstance(value, numeric_types) and not isinstance(value, bool):
            text = f"{float(value):.3f}".rstrip("0").rstrip(".")
            return text if text else "0"
    except Exception:
        pass
    return str(value)


def format_plot_label(label):
    text = "" if label is None else str(label).strip()
    if not text:
        return ""
    text = text.replace("$", "")
    text = text.replace("\\", "")
    text = text.replace("{", "").replace("}", "")
    text = text.replace("alpha", "α").replace("beta", "β")
    text = text.replace("_", "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_directory_text(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser())
    except Exception:
        return ""


def _existing_directory_or_empty(value):
    text = _normalize_directory_text(value)
    if not text:
        return ""
    try:
        return text if Path(text).is_dir() else ""
    except Exception:
        return ""


def get_last_spectrum_directory(options=None):
    if options is None:
        options = GLOBAL_OPTIONS
    return _existing_directory_or_empty(_get_last_spectrum_directory_state(options))


def set_last_spectrum_directory(options, directory):
    if options is None:
        return ""
    normalized = _normalize_directory_text(directory)
    if normalized:
        try:
            path_obj = Path(normalized)
            if path_obj.exists() and path_obj.is_file():
                normalized = str(path_obj.resolve().parent)
        except Exception:
            pass
    options.last_spectrum_directory = normalized
    options._last_spectrum_directory = normalized
    return normalized


def _update_last_spectrum_directory_for_file(options, filename):
    if options is None or not filename:
        return ""
    directory = os.path.dirname(os.path.abspath(filename))
    return set_last_spectrum_directory(options, directory)


def _get_last_spectrum_directory_state(options):
    if options is None:
        return ""
    primary = _normalize_directory_text(getattr(options, "last_spectrum_directory", DEFAULT_LAST_SPECTRUM_DIRECTORY))
    if primary:
        return primary
    return _normalize_directory_text(getattr(options, "_last_spectrum_directory", DEFAULT_LAST_SPECTRUM_DIRECTORY))


def _read_current_ini_last_spectrum_directory(path: Path = INI_PATH):
    if not path.exists():
        return ""
    try:
        current_section = ""
        options_value = ""
        recent_value = ""
        with path.open("r", encoding="utf-8") as fp:
            for line in fp:
                stripped = line.strip()
                if not stripped or stripped.startswith(("#", ";")):
                    continue
                if stripped.startswith("[") and stripped.endswith("]"):
                    current_section = stripped[1:-1].strip().lower()
                    continue
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip().lower()
                value = value.strip()
                if key in {"last spectrum directory", "lastspectrumdirectory", "last_spectrum_directory"}:
                    if current_section == "options":
                        options_value = value
                    elif current_section == "recent":
                        recent_value = value
        return _existing_directory_or_empty(options_value or recent_value)
    except Exception:
        return ""


def _build_elio_option_values(source_options):
    def get_value(*names, default=None):
        return _source_option_value(source_options, *names, default=default)

    def as_float(*names, default=0.0):
        parsed = parse_float_text(get_value(*names, default=default))
        return default if parsed is None else parsed

    def as_int(*names, default=0):
        parsed = parse_float_text(get_value(*names, default=default))
        return default if parsed is None else int(round(parsed))

    def as_bool(*names, default=False):
        parsed = parse_bool_text(get_value(*names, default=default))
        return default if parsed is None else parsed

    filter_material = _normalize_elio_filter_material(
        get_value("ELIO filter material", "elio_filter_material", default=ELIO_DEFAULTS["filter_material"])
    )
    if filter_material is None:
        filter_material_text = "None"
    else:
        filter_material_text = str(filter_material)

    working_distance = as_float(
        "ELIO working distance mm",
        "elio_working_distance_mm",
        "ELIO sample distance mm",
        "elio_sample_distance_mm",
        default=ELIO_DEFAULTS["working_distance_mm"],
    )

    tube_anode = _normalize_tube_anode(get_value("ELIO tube anode", "elio_tube_anode", default=ELIO_DEFAULTS["tube_anode"]))
    tube_current_ma = as_float("ELIO tube current mA", "elio_tube_current_ma", default=ELIO_DEFAULTS["tube_current_ma"])
    tube_window_material = str(get_value("ELIO tube window material", "elio_tube_window_material", default=ELIO_DEFAULTS["tube_window_material"]))
    tube_window_thickness_um = as_float("ELIO tube window thickness um", "elio_tube_window_thickness_um", default=ELIO_DEFAULTS["tube_window_thickness_um"])
    filter_thickness_um = as_float("ELIO filter thickness um", "elio_filter_thickness_um", default=ELIO_DEFAULTS["filter_thickness_um"])
    air_path_mm = as_float("ELIO air path mm", "elio_air_path_mm", default=ELIO_DEFAULTS["air_path_mm"])
    incident_angle_deg = as_float("ELIO incident angle deg", "elio_incident_angle_deg", default=ELIO_DEFAULTS["incident_angle_deg"])
    takeoff_angle_deg = as_float("ELIO takeoff angle deg", "elio_takeoff_angle_deg", default=ELIO_DEFAULTS["takeoff_angle_deg"])
    detector_composition = str(get_value("ELIO detector composition", "elio_detector_composition", default=ELIO_DEFAULTS["detector_composition"]))
    detector_window_material = str(get_value("ELIO detector window material", "elio_detector_window_material", default=ELIO_DEFAULTS["detector_window_material"]))
    detector_window_thickness_um = as_float("ELIO detector window thickness um", "elio_detector_window_thickness_um", default=ELIO_DEFAULTS["detector_window_thickness_um"])
    silicon_detector_thickness_um = as_float("ELIO silicon detector thickness um", "elio_silicon_detector_thickness_um", default=ELIO_DEFAULTS["silicon_detector_thickness_um"])
    detector_dead_layer_um = as_float("ELIO detector dead layer um", "elio_detector_dead_layer_um", default=ELIO_DEFAULTS["detector_dead_layer_um"])
    detector_area_mm2 = as_float("ELIO detector area mm2", "elio_detector_area_mm2", default=ELIO_DEFAULTS["detector_area_mm2"])
    detector_noise_eV = as_float("ELIO detector noise eV", "elio_detector_noise_eV", "ELIO detector resolution eV", "elio_detector_resolution_eV", default=ELIO_DEFAULTS["detector_noise_eV"])
    detector_fano_factor = as_float("ELIO detector Fano factor", "elio_detector_fano_factor", default=ELIO_DEFAULTS["detector_fano_factor"])
    pileup_factor = as_float("ELIO pileup factor", "elio_pileup_factor", default=ELIO_DEFAULTS["pileup_factor"])
    spectrometer_zero_keV = as_float("ELIO spectrometer zero keV", "elio_spectrometer_zero_keV", default=ELIO_DEFAULTS["spectrometer_zero_keV"])
    spectrometer_gain_keV_ch = as_float("ELIO spectrometer gain keV/ch", "elio_spectrometer_gain_keV_ch", default=ELIO_DEFAULTS["spectrometer_gain_keV_ch"])
    maximum_escape_peaks = as_int("ELIO maximum escape peaks", "elio_maximum_escape_peaks", default=ELIO_DEFAULTS["maximum_escape_peaks"])
    flux_photons_s = as_float("ELIO flux photons/s", "elio_flux_photons_s", default=ELIO_DEFAULTS["flux_photons_s"])
    acquisition_time_s = as_float("ELIO acquisition time s", "elio_acquisition_time_s", default=ELIO_DEFAULTS["acquisition_time_s"])
    secondary_excitation = as_bool("ELIO secondary excitation", "elio_secondary_excitation", default=ELIO_DEFAULTS["secondary_excitation"])
    tertiary_excitation = as_bool("ELIO tertiary excitation", "elio_tertiary_excitation", default=ELIO_DEFAULTS["tertiary_excitation"])
    montecarlo_correction = as_bool("ELIO MonteCarlo correction", "elio_montecarlo_correction", default=ELIO_DEFAULTS["montecarlo_correction"])

    return {
        "ELIO tube anode": tube_anode,
        "ELIO tube current mA": f"{float(tube_current_ma):.12g}",
        "ELIO tube window material": tube_window_material,
        "ELIO tube window thickness um": f"{float(tube_window_thickness_um):.12g}",
        "ELIO filter material": filter_material_text,
        "ELIO filter thickness um": f"{float(filter_thickness_um):.12g}",
        "ELIO air path mm": f"{float(air_path_mm):.12g}",
        "ELIO working distance mm": f"{float(working_distance):.12g}",
        "ELIO incident angle deg": f"{float(incident_angle_deg):.12g}",
        "ELIO takeoff angle deg": f"{float(takeoff_angle_deg):.12g}",
        "ELIO detector composition": detector_composition,
        "ELIO detector window material": detector_window_material,
        "ELIO detector window thickness um": f"{float(detector_window_thickness_um):.12g}",
        "ELIO silicon detector thickness um": f"{float(silicon_detector_thickness_um):.12g}",
        "ELIO detector dead layer um": f"{float(detector_dead_layer_um):.12g}",
        "ELIO detector area mm2": f"{float(detector_area_mm2):.12g}",
        "ELIO detector noise eV": f"{float(detector_noise_eV):.12g}",
        "ELIO detector Fano factor": f"{float(detector_fano_factor):.12g}",
        "ELIO pileup factor": f"{float(pileup_factor):.12g}",
        "ELIO spectrometer zero keV": f"{float(spectrometer_zero_keV):.12g}",
        "ELIO spectrometer gain keV/ch": f"{float(spectrometer_gain_keV_ch):.12g}",
        "ELIO maximum escape peaks": str(maximum_escape_peaks),
        "ELIO flux photons/s": f"{float(flux_photons_s):.12g}",
        "ELIO acquisition time s": f"{float(acquisition_time_s):.12g}",
        "ELIO secondary excitation": str(bool(secondary_excitation)),
        "ELIO tertiary excitation": str(bool(tertiary_excitation)),
        "ELIO MonteCarlo correction": str(bool(montecarlo_correction)),
    }


def format_table_label(label):
    text = format_plot_label(label)
    text = text.replace("α", "a").replace("β", "b")
    return text


def to_qcolor(color, default="black"):
    if isinstance(color, QColor):
        return QColor(color)
    if color is None:
        return QColor(default)
    if isinstance(color, (tuple, list)):
        try:
            components = [float(component) for component in color]
            if components and max(components) <= 1.0:
                components = [component * 255.0 for component in components]
            if len(color) >= 4:
                return QColor(
                    int(round(components[0])),
                    int(round(components[1])),
                    int(round(components[2])),
                    int(round(components[3])),
                )
            if len(color) >= 3:
                return QColor(
                    int(round(components[0])),
                    int(round(components[1])),
                    int(round(components[2])),
                )
        except Exception:
            pass
    try:
        rgba = matplotlib.colors.to_rgba(color)
        return QColor(
            int(round(rgba[0] * 255)),
            int(round(rgba[1] * 255)),
            int(round(rgba[2] * 255)),
            int(round(rgba[3] * 255)),
        )
    except Exception:
        pass
    try:
        return QColor(str(color))
    except Exception:
        return QColor(default)


SPECTRUM_COLOR_CYCLE = [
    "black",
    "red",
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#d62728",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#7f7f7f",
    "#bcbd22",
    "#17becf",
]


def spectrum_color_for_index(index):
    if int(index) < 0:
        return SPECTRUM_COLOR_CYCLE[0]
    return SPECTRUM_COLOR_CYCLE[int(index) % len(SPECTRUM_COLOR_CYCLE)]


FP_LINE_YIELDS = {
    "K": 1.00,
    "KA": 1.00,
    "KB": 0.18,
    "L": 0.35,
    "LA": 0.35,
    "LB": 0.12,
    "M": 0.08,
    "MA": 0.08,
    "MB": 0.03,
}


FP_LINE_TYPE_FACTORS = {
    "K": 1.00,
    "L": 0.65,
    "M": 0.35,
}


def fp_detector_efficiency(energy):
    try:
        energy = float(energy)
    except Exception:
        return 1.0
    if energy <= 0:
        return 1.0
    return max(0.20, min(1.0, math.exp(-energy / 45.0)))


def fp_absorption_correction(energy):
    try:
        energy = float(energy)
    except Exception:
        return 1.0
    if energy <= 0:
        return 1.0
    return 1.0 + 2.0 / max(energy, 1.0)


def parse_fp_label(label):
    text = format_table_label(label)
    match = re.search(r"\b([A-Z][a-z]?)\s*([KLM])\s*([ab]?)", text)
    if not match:
        return "", ""
    element = match.group(1)
    family = match.group(2).upper()
    suffix = match.group(3).upper()
    line = family + suffix if suffix else family
    return element, line


def fp_sensitivity_factor(line, energy):
    family = line[:1].upper() if line else ""
    line_key = line.upper()
    line_yield = FP_LINE_YIELDS.get(line_key, FP_LINE_YIELDS.get(family, 1.0))
    line_type = FP_LINE_TYPE_FACTORS.get(family, 1.0)
    detector = fp_detector_efficiency(energy)
    absorption = fp_absorption_correction(energy)
    factor = line_yield * line_type * detector / absorption
    return factor if factor > 0 else 1.0


def format_fp_number(value):
    try:
        value = float(value)
    except Exception:
        return ""
    if value != 0 and abs(value) < 0.001:
        return f"{value:.3e}"
    return f"{value:.3f}".rstrip("0").rstrip(".")


def load_xraylib():
    try:
        import xraylib
    except Exception as exc:
        return None, exc
    return xraylib, None


_PERIODIC_TABLE_SYMBOLS = (
    "H", "He",
    "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar",
    "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr",
    "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
    "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy",
    "Ho", "Er", "Tm", "Yb", "Lu",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn",
    "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf",
    "Es", "Fm", "Md", "No", "Lr",
    "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc",
    "Lv", "Ts", "Og",
)
_PERIODIC_TABLE_SYMBOL_TO_Z = {symbol: index + 1 for index, symbol in enumerate(_PERIODIC_TABLE_SYMBOLS)}


def parse_xrf_label(label):
    text = format_table_label(label)
    match = re.search(r"\b([A-Z][a-z]?)\s*([KLM])\s*([abAB]?)", text)
    if not match:
        return "", ""
    element = match.group(1)
    family = match.group(2).upper()
    suffix = match.group(3).upper()
    return element, family + suffix if suffix else family


def _normalize_template_line_label(line_label):
    text = "" if line_label is None else str(line_label).strip()
    if not text:
        return ""
    text = text.replace("Α", "A").replace("Β", "B").replace("Γ", "G")
    text = text.replace("α", "alpha").replace("β", "beta").replace("γ", "gamma")
    text = re.sub(r"\balpha\b", "a", text, flags=re.IGNORECASE)
    text = re.sub(r"\bbeta\b", "b", text, flags=re.IGNORECASE)
    text = re.sub(r"\bgamma\b", "g", text, flags=re.IGNORECASE)
    text = re.sub(r"[\s\-_./]+", "", text)
    text = re.sub(r"[^A-Za-z0-9]+", "", text)
    return text.lower()


def _template_line_search_text(line_label):
    text = "" if line_label is None else str(line_label).strip()
    if not text:
        return "", ""
    text = text.replace("Α", "A").replace("Β", "B").replace("Γ", "G")
    text = text.replace("α", " alpha ").replace("β", " beta ").replace("γ", " gamma ")
    text = re.sub(r"\balpha\b", " a ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bbeta\b", " b ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bgamma\b", " g ", text, flags=re.IGNORECASE)
    text = re.sub(r"[^A-Za-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text, text.replace(" ", "")


def _normalize_template_line_key(line_label):
    text = "" if line_label is None else str(line_label).strip().lower()
    if not text:
        return ""
    text = text.replace("α", "alpha").replace("β", "beta").replace("γ", "gamma")
    text = text.replace("αλ", "alpha").replace("βl", "beta")
    text = re.sub(r"alpha", "a", text)
    text = re.sub(r"beta", "b", text)
    text = re.sub(r"gamma", "g", text)
    text = re.sub(r"[^a-z0-9]+", "", text)
    return text


def _template_line_display_label(element, line_label):
    element_text = "" if element is None else str(element).strip()
    line_text = "" if line_label is None else str(line_label).strip()
    if not line_text:
        return element_text
    if not element_text:
        return line_text
    if re.match(rf"^{re.escape(element_text)}\b", line_text, flags=re.IGNORECASE):
        return line_text
    return f"{element_text} {line_text}"


def _xraylib_family_from_line_name(line_name):
    text = "" if line_name is None else str(line_name).strip().upper()
    if text.startswith(("KA", "KB")):
        return "K"
    if text.startswith(("LA", "LB", "LG")):
        return "L"
    if text.startswith("MA"):
        return "M"
    return ""


def xraylib_shell_from_template_line(line_label, xrl=None):
    if xrl is None:
        xrl, _exc = load_xraylib()
    search_text, compact_text = _template_line_search_text(line_label)
    family = ""
    if re.search(r"\bka\d*\b", search_text) or re.search(r"\bk\s*a\d*\b", search_text):
        family = "K"
    elif re.search(r"\bkb\d*\b", search_text) or re.search(r"\bk\s*b\d*\b", search_text):
        family = "K"
    elif re.search(r"\bla\d*\b", search_text) or re.search(r"\bl\s*a\d*\b", search_text):
        family = "L"
    elif re.search(r"\blb\d*\b", search_text) or re.search(r"\bl\s*b\d*\b", search_text) or re.search(r"\blg\d*\b", search_text) or re.search(r"\bl\s*g\d*\b", search_text):
        family = "L"
    elif re.search(r"\bma\d*\b", search_text) or re.search(r"\bm\s*a\d*\b", search_text):
        family = "M"
    elif re.search(r"(^|\s)k(\s|$)", search_text):
        family = "K"
    elif re.search(r"(^|\s)l(\s|$)", search_text):
        family = "L"
    elif re.search(r"(^|\s)m(\s|$)", search_text):
        family = "M"
    if xrl is None or not family:
        return None, family
    return _xraylib_shell_code(family, xrl), family


def _xraylib_line_candidates(xrl):
    if xrl is None:
        return []
    names = ("KA_LINE", "KB_LINE", "LA_LINE", "LB_LINE", "LG_LINE", "MA_LINE", "MA1_LINE", "LG1_LINE")
    return [(name, getattr(xrl, name, None)) for name in names if getattr(xrl, name, None) is not None]


def xraylib_line_from_template(line_label, element=None, energy_keV=None, xrl=None):
    if xrl is None:
        xrl, _exc = load_xraylib()
    search_text, compact_text = _template_line_search_text(line_label)
    if xrl is None:
        return None, "", "", f"xraylib is not available; unable to map template line {line_label!r}."

    explicit_map = (
        (r"\bka\d*\b|\bk\s*a\d*\b", "KA_LINE", "K"),
        (r"\bkb\d*\b|\bk\s*b\d*\b", "KB_LINE", "K"),
        (r"\bla\d*\b|\bl\s*a\d*\b", "LA_LINE", "L"),
        (r"\blb\d*\b|\bl\s*b\d*\b", "LB_LINE", "L"),
        (r"\blg\d*\b|\bl\s*g\d*\b", "LG_LINE", "L"),
        (r"\bma\d*\b|\bm\s*a\d*\b", "MA_LINE", "M"),
    )
    for pattern, attr_name, family in explicit_map:
        if re.search(pattern, search_text):
            actual_name = attr_name
            line_code = getattr(xrl, attr_name, None)
            if line_code is None and attr_name == "MA_LINE":
                actual_name = "MA1_LINE"
                line_code = getattr(xrl, "MA1_LINE", None)
            if line_code is None and attr_name == "LG_LINE":
                actual_name = "LG1_LINE"
                line_code = getattr(xrl, "LG1_LINE", None)
            if line_code is None:
                continue
            return line_code, f"xraylib.{actual_name}", family, ""

    if re.search(r"(^|\s)k(\s|$)", search_text):
        line_code = getattr(xrl, "KA_LINE", None)
        if line_code is not None:
            return line_code, "xraylib.KA_LINE", "K", ""
    if re.search(r"(^|\s)l(\s|$)", search_text):
        line_code = getattr(xrl, "LA_LINE", None)
        if line_code is not None:
            return line_code, "xraylib.LA_LINE", "L", ""
    if re.search(r"(^|\s)m(\s|$)", search_text):
        line_code = getattr(xrl, "MA_LINE", None)
        actual_name = "MA_LINE"
        if line_code is None:
            actual_name = "MA1_LINE"
            line_code = getattr(xrl, "MA1_LINE", None)
        if line_code is not None:
            return line_code, f"xraylib.{actual_name}", "M", ""

    z = _xraylib_atomic_number(xrl, element) if element else 0
    candidates = _xraylib_line_candidates(xrl)
    if not candidates:
        return None, "", "", f"Unable to map template line {line_label!r}; no xraylib line constants are available."

    if z > 0:
        if z <= 20:
            preferred = ("KA_LINE", "LA_LINE", "MA_LINE")
        else:
            preferred = ()
        if preferred:
            for attr_name in preferred:
                actual_name = attr_name
                code = getattr(xrl, attr_name, None)
                if code is None and attr_name == "MA_LINE":
                    actual_name = "MA1_LINE"
                    code = getattr(xrl, "MA1_LINE", None)
                if code is not None:
                    return code, f"xraylib.{actual_name}", _xraylib_family_from_line_name(attr_name), (
                        f"Unrecognized template line {line_label!r}; using {actual_name} for light element {element}."
                    )

        target_energy = parse_float_text(energy_keV)
        if target_energy is not None and np.isfinite(target_energy) and target_energy > 0:
            best_name = None
            best_code = None
            best_family = ""
            best_distance = None
            for attr_name, code in candidates:
                try:
                    line_energy = float(xrl.LineEnergy(int(z), code))
                except Exception:
                    continue
                if not np.isfinite(line_energy) or line_energy <= 0:
                    continue
                distance = abs(line_energy - target_energy)
                if best_distance is None or distance < best_distance:
                    best_distance = distance
                    best_name = attr_name
                    best_code = code
                    best_family = _xraylib_family_from_line_name(attr_name)
            if best_code is not None:
                return best_code, f"xraylib.{best_name}", best_family, (
                    f"Unrecognized template line {line_label!r}; using {best_name} selected from observed energy {format_fp_number(target_energy)} keV."
                )

    fallback_order = ("LA_LINE", "KA_LINE", "MA_LINE", "LB_LINE", "KB_LINE", "LG_LINE")
    if z > 0 and z <= 20:
        fallback_order = ("KA_LINE", "LA_LINE", "MA_LINE", "KB_LINE", "LB_LINE", "LG_LINE")
    for attr_name in fallback_order:
        actual_name = attr_name
        code = getattr(xrl, attr_name, None)
        if code is None and attr_name == "MA_LINE":
            actual_name = "MA1_LINE"
            code = getattr(xrl, "MA1_LINE", None)
        if code is None and attr_name == "LG_LINE":
            actual_name = "LG1_LINE"
            code = getattr(xrl, "LG1_LINE", None)
        if code is not None:
            return code, f"xraylib.{actual_name}", _xraylib_family_from_line_name(attr_name), (
                f"Unrecognized template line {line_label!r}; using {actual_name} as fallback."
            )

    return None, "", "", f"Unable to map template line {line_label!r} to an xraylib line."


def xraylib_line_name(line_const, xrl=None):
    if xrl is None:
        xrl, _exc = load_xraylib()
    if xrl is None or line_const is None:
        return ""
    candidates = (
        "KA1_LINE", "KA2_LINE", "KA_LINE",
        "KB1_LINE", "KB2_LINE", "KB_LINE",
        "LA1_LINE", "LA2_LINE", "LA_LINE",
        "LB1_LINE", "LB2_LINE", "LB_LINE",
        "LG1_LINE", "LG2_LINE", "LG_LINE",
        "MA1_LINE", "MA2_LINE", "MA_LINE",
    )
    for attr_name in candidates:
        value = getattr(xrl, attr_name, None)
        if value is not None and value == line_const:
            return f"xraylib.{attr_name}"
    return ""


def _xraylib_atomic_number(xrl, element):
    try:
        if xrl is not None:
            return int(xrl.SymbolToAtomicNumber(element))
    except Exception:
        pass
    symbol = "" if element is None else str(element).strip()
    if not symbol:
        return 0
    symbol = symbol[:1].upper() + symbol[1:].lower()
    return int(_PERIODIC_TABLE_SYMBOL_TO_Z.get(symbol, 0))


def xraylib_radrate_line_from_template(line_label, generic_line_const, xrl):
    if xrl is None or generic_line_const is None:
        return generic_line_const

    normalized = _normalize_template_line_key(line_label)
    generic_name = xraylib_line_name(generic_line_const, xrl)
    family = _xraylib_family_from_line_name(generic_name)

    def pick(*attr_names):
        for attr_name in attr_names:
            value = getattr(xrl, attr_name, None)
            if value is not None:
                return value
        return generic_line_const

    explicit_map = (
        (("ka1", "kalpha1", "ka", "kalpha"), ("KA1_LINE", "KA_LINE")),
        (("ka2", "kalpha2"), ("KA2_LINE", "KA_LINE")),
        (("kb1", "kbeta1", "kb", "kbeta"), ("KB1_LINE", "KB_LINE")),
        (("kb2", "kbeta2"), ("KB2_LINE", "KB_LINE")),
        (("la1", "lalpha1", "la", "lalpha"), ("LA1_LINE", "LA_LINE")),
        (("la2", "lalpha2"), ("LA2_LINE", "LA_LINE")),
        (("lb1", "lbeta1", "lb", "lbeta"), ("LB1_LINE", "LB_LINE")),
        (("lb2", "lbeta2"), ("LB2_LINE", "LB_LINE")),
        (("lg1", "lgamma1", "lg", "lgamma"), ("LG1_LINE", "LG_LINE")),
        (("ma1", "malpha1", "ma", "malpha"), ("MA1_LINE", "MA_LINE")),
    )
    for aliases, attr_names in explicit_map:
        if any(normalized.endswith(alias) or alias in normalized for alias in aliases):
            return pick(*attr_names)

    if family == "K":
        return pick("KA1_LINE", "KA_LINE")
    if family == "L":
        return pick("LA1_LINE", "LA_LINE")
    if family == "M":
        return pick("MA1_LINE", "MA_LINE")
    return generic_line_const


def calculate_xray_tube_spectrum(anode, emax_keV, energy_grid=None, step_keV=0.05, model=None, correction_exponent=None, source_options=None):
    notes = []
    model_name = _normalize_tube_spectrum_model(model)
    elio_params = get_elio_parameters(source_options) if model_name == "ELIO" else None
    anode_symbol = _normalize_tube_anode(elio_params["tube_anode"] if elio_params is not None else anode)
    if model is not None and model_name == "No Correction" and str(model).strip():
        text = str(model).strip()
        if text.lower() not in {"kramers", "legacy"}:
            notes.append(f"Unrecognized tube spectrum model {model!r}; using No Correction.")
    xrl, _exc = load_xraylib()
    z_anode = _xraylib_atomic_number(xrl, anode_symbol)
    if z_anode <= 0:
        notes.append(f"Invalid tube anode symbol: {anode!r}.")
        return {
            "anode": anode_symbol,
            "z_anode": 0,
            "emax_keV": None,
            "model": model_name,
            "correction_exponent": None,
            "energy_keV": np.array([], dtype=float),
            "intensity": np.array([], dtype=float),
            "normalization": "unit_area",
            "notes": notes,
        }

    emax = parse_float_text(emax_keV)
    if emax is None or not np.isfinite(emax) or emax <= 0:
        notes.append(f"Invalid tube maximum energy: {emax_keV!r}.")
        return {
            "anode": anode_symbol,
            "z_anode": z_anode,
            "emax_keV": emax,
            "model": model_name,
            "correction_exponent": None,
            "energy_keV": np.array([], dtype=float),
            "intensity": np.array([], dtype=float),
            "normalization": "unit_area",
            "notes": notes,
        }

    if energy_grid is None:
        step = parse_float_text(step_keV)
        if step is None or not np.isfinite(step) or step <= 0:
            step = 0.05
        start = 1.0 if emax > 1.0 else max(emax / 100.0, 1e-3)
        if start >= emax:
            start = max(min(emax * 0.5, emax - step), 1e-3)
        grid = np.arange(start, emax + step * 0.5, step, dtype=float)
    else:
        try:
            grid = np.asarray(energy_grid, dtype=float).reshape(-1)
        except Exception:
            notes.append("Invalid energy grid for tube spectrum.")
            return {
                "anode": anode_symbol,
                "z_anode": z_anode,
                "emax_keV": emax,
                "model": model_name,
                "correction_exponent": None,
                "energy_keV": np.array([], dtype=float),
                "intensity": np.array([], dtype=float),
                "normalization": "unit_area",
                "notes": notes,
            }
        grid = grid[np.isfinite(grid)]

    original_grid_size = int(grid.size)
    grid = grid[np.isfinite(grid)]
    grid = grid[(grid > 0) & (grid <= emax)]
    if original_grid_size > 0 and grid.size < original_grid_size:
        notes.append("Tube spectrum energy grid was clipped to the 0 < E <= Emax interval.")
    if grid.size == 0:
        notes.append("Tube spectrum energy grid is empty.")
        return {
            "anode": anode_symbol,
            "z_anode": z_anode,
            "emax_keV": emax,
            "model": model_name,
            "correction_exponent": None,
            "energy_keV": np.array([], dtype=float),
            "intensity": np.array([], dtype=float),
            "normalization": "unit_area",
            "notes": notes,
        }

    grid = np.unique(np.sort(grid))
    intensity = np.zeros_like(grid, dtype=float)
    mask = (grid > 0) & (grid < emax)
    exponent_value = None
    base_model_name = "Modified Kramers" if model_name == "ELIO" else model_name
    if np.any(mask):
        if base_model_name == "No Correction":
            exponent_value = None
            intensity[mask] = 1.0
        elif base_model_name == "Kramers":
            exponent_value = None
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                intensity[mask] = z_anode * (emax - grid[mask]) / grid[mask]
        else:
            exponent_value = parse_float_text(correction_exponent)
            if exponent_value is None or not np.isfinite(exponent_value):
                exponent_value = DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT
                notes.append(f"Invalid Kramers correction exponent {correction_exponent!r}; using {exponent_value}.")
            if exponent_value < 0:
                notes.append(f"Negative Kramers correction exponent {exponent_value}; using its absolute value.")
                exponent_value = abs(exponent_value)
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                intensity[mask] = z_anode * (emax - grid[mask]) * np.power(grid[mask], exponent_value - 1.0) / np.power(emax, exponent_value)
    intensity[~np.isfinite(intensity)] = 0.0
    if model_name == "ELIO" and intensity.size:
        transmission = _elio_instrument_transmission(grid, source_options)
        if transmission.size == intensity.size:
            current_scale = float(elio_params["tube_current_ma"]) / float(ELIO_DEFAULTS["tube_current_ma"])
            intensity *= current_scale
            intensity *= transmission
            notes.append("ELIO tube spectrum includes tube window, optional filter, air path and incidence/takeoff attenuation.")
    area = float(np.trapz(intensity, grid))
    if area <= 0:
        notes.append("Tube spectrum has zero area; Kramers continuum unavailable.")
        return {
            "anode": anode_symbol,
            "z_anode": z_anode,
            "emax_keV": emax,
            "model": model_name,
            "correction_exponent": exponent_value if model_name in {"Modified Kramers", "ELIO"} else None,
            "energy_keV": grid,
            "intensity": np.zeros_like(grid, dtype=float),
            "normalization": "unit_area",
            "notes": notes,
        }
    intensity /= area
    if model_name == "Modified Kramers":
        notes.append(
            f"Modified Kramers tube spectrum normalized to unit area over {grid.size} points "
            f"with exponent {exponent_value if exponent_value is not None else DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT}."
        )
    elif model_name == "ELIO":
        notes.append(
            f"ELIO tube spectrum normalized to unit area over {grid.size} points "
            f"with Modified Kramers base model and ELIO transmission corrections."
        )
    elif model_name == "No Correction":
        notes.append(f"No Correction tube spectrum normalized to unit area over {grid.size} points.")
    else:
        notes.append(f"Kramers tube spectrum normalized to unit area over {grid.size} points.")
    return {
        "anode": anode_symbol,
        "z_anode": z_anode,
        "emax_keV": emax,
        "model": model_name,
        "correction_exponent": exponent_value if model_name in {"Modified Kramers", "ELIO"} else None,
        "energy_keV": grid,
        "intensity": intensity,
        "normalization": "unit_area",
        "notes": notes,
    }


def _tube_spectrum_weight_at_energy(energy_keV, tube_spectrum):
    if not tube_spectrum:
        return 1.0
    energy = parse_float_text(energy_keV)
    if energy is None or not np.isfinite(energy) or energy <= 0:
        return 1.0
    grid = np.asarray(tube_spectrum.get("energy_keV", []), dtype=float).reshape(-1)
    intensity = np.asarray(tube_spectrum.get("intensity", []), dtype=float).reshape(-1)
    if grid.size == 0 or intensity.size == 0 or grid.size != intensity.size:
        return 1.0
    if energy < grid[0] or energy > grid[-1]:
        return 0.0
    return float(np.interp(energy, grid, intensity, left=0.0, right=0.0))


def _xraylib_const(xrl, names):
    for name in names:
        value = getattr(xrl, name, None)
        if value is not None:
            return value
    return None


def _xraylib_shell_code(shell, xrl):
    shell = (shell or "").upper()[:1]
    candidates = {
        "K": ["K_SHELL"],
        "L": ["L3_SHELL", "L2_SHELL", "L1_SHELL", "L_SHELL"],
        "M": ["M5_SHELL", "M4_SHELL", "M3_SHELL", "M_SHELL"],
    }.get(shell, [])
    return _xraylib_const(xrl, candidates)


def _shell_edge_energy(xrl, z, shell_codes):
    if xrl is None or z <= 0:
        return None
    edge_fn = getattr(xrl, "EdgeEnergy", None)
    if edge_fn is None:
        return None
    for shell_code in shell_codes:
        if shell_code is None:
            continue
        try:
            edge = float(edge_fn(int(z), shell_code))
        except Exception:
            continue
        if np.isfinite(edge) and edge > 0:
            return edge
    return None


def get_excitable_lines_for_element(z, tube_emax_keV, xrl=None):
    notes = []
    emax = parse_float_text(tube_emax_keV)
    if z is None or int(z) <= 0:
        notes.append(f"Invalid atomic number: {z!r}.")
        return {
            "z": 0,
            "tube_emax_keV": emax,
            "line_families": set(),
            "shells": {},
            "edges": {},
            "notes": notes,
        }
    if emax is None or not np.isfinite(emax) or emax <= 0:
        notes.append(f"Invalid tube maximum energy: {tube_emax_keV!r}.")
        return {
            "z": int(z),
            "tube_emax_keV": emax,
            "line_families": set(),
            "shells": {},
            "edges": {},
            "notes": notes,
        }
    if xrl is None:
        xrl, _exc = load_xraylib()

    shell_groups = [
        ("K", ("K_SHELL",), ("K", "KA", "KB")),
        ("L", ("L3_SHELL", "L2_SHELL", "L1_SHELL", "L_SHELL"), ("L", "LA", "LB")),
        ("M", ("M5_SHELL", "M4_SHELL", "M3_SHELL", "M2_SHELL", "M1_SHELL", "M_SHELL"), ("M", "MA", "MB")),
    ]

    line_families = set()
    shells = {}
    edges = {}
    for family, shell_names, family_lines in shell_groups:
        shell_code = _xraylib_const(xrl, shell_names)
        if shell_code is None:
            notes.append(f"{family}-shell not available in xraylib.")
            continue
        edge = _shell_edge_energy(xrl, int(z), [shell_code])
        shells[family] = shell_code
        edges[family] = edge
        if edge is not None and emax > edge:
            line_families.update(family_lines)

    return {
        "z": int(z),
        "tube_emax_keV": emax,
        "line_families": line_families,
        "shells": shells,
        "edges": edges,
        "notes": notes,
    }


def get_xraylib_line_code(line_label, xrl=None):
    line_code, _line_name, family, _note = xraylib_line_from_template(line_label, xrl=xrl)
    return line_code, family


def get_fluorescence_yield(element, shell, xrl=None):
    if xrl is None:
        xrl, _exc = load_xraylib()
    if xrl is None:
        return 1.0, "xraylib is not available; neutral fluorescence yield used."
    z = _xraylib_atomic_number(xrl, element)
    shell_code = _xraylib_shell_code(shell, xrl)
    if z <= 0 or shell_code is None:
        return 1.0, f"Neutral fluorescence yield used for {element} {shell}."
    try:
        value = float(xrl.FluorYield(z, shell_code))
    except Exception as exc:
        return 1.0, f"Neutral fluorescence yield used for {element} {shell}: {exc}"
    if value <= 0:
        return 1.0, f"Neutral fluorescence yield used for {element} {shell}: unavailable value."
    return value, ""


def get_line_rate(
    element,
    line_const_for_cs,
    xrl=None,
    line_label=None,
    line_name=None,
    line_const_for_radrate=None,
    line_name_for_radrate=None,
):
    if xrl is None:
        xrl, _exc = load_xraylib()
    if xrl is None:
        return 1.0, "xraylib is not available; neutral line rate used."
    z = _xraylib_atomic_number(xrl, element)
    if line_const_for_radrate is None:
        line_const_for_radrate = line_const_for_cs
    if line_name_for_radrate is None:
        line_name_for_radrate = line_name
    if z <= 0 or line_const_for_radrate is None:
        if line_label and line_name:
            return 1.0, f"Line label not recognized for {element}: {line_label}. Fallback line used: {line_name}."
        if line_name:
            return 1.0, f"Line code unavailable for {element}; fallback line used: {line_name}."
        return 1.0, f"Neutral line rate used for {element}: unavailable line code."
    display_label = _template_line_display_label(element, line_label)
    tried_lines = []
    candidates = []
    if line_const_for_radrate is not None:
        candidates.append((line_const_for_radrate, line_name_for_radrate))
    if line_const_for_cs is not None and line_const_for_cs != line_const_for_radrate:
        candidates.append((line_const_for_cs, line_name))
    for candidate_code, candidate_name in candidates:
        if candidate_name:
            tried_lines.append(candidate_name)
        try:
            value = float(xrl.RadRate(z, candidate_code))
        except Exception:
            continue
        if value > 0:
            if line_const_for_radrate is not None and candidate_code != line_const_for_radrate:
                return value, f"xraylib RadRate fallback for {display_label}: used {candidate_name} after {line_name_for_radrate} failed."
            return value, ""
    if tried_lines:
        if line_name_for_radrate and line_name and line_name_for_radrate != line_name:
            return 1.0, (
                f"xraylib RadRate failed for {display_label} using {line_name_for_radrate} and {line_name}. "
                f"Fallback neutral line rate used."
            )
        if line_name_for_radrate:
            return 1.0, f"xraylib RadRate failed for {display_label} using {line_name_for_radrate}. Fallback neutral line rate used."
        if line_name:
            return 1.0, f"xraylib RadRate failed for {display_label} using {line_name}. Fallback neutral line rate used."
    return 1.0, f"Neutral line rate used for {element}: unavailable line rate."


def detector_efficiency(energy_keV, source_options=None):
    # Step 1 intentionally uses a neutral detector response unless ELIO is selected.
    # ELIO uses the code-level detector preset so the PF correction path can include
    # the Be window and an intrinsic SDD absorption approximation.
    model = _normalize_tube_spectrum_model(getattr(source_options, "tube_spectrum_model", None)) if source_options is not None else ""
    if model == "ELIO":
        return _elio_detector_efficiency(energy_keV, source_options=source_options)
    energy = np.asarray(energy_keV, dtype=float)
    return np.ones_like(energy, dtype=float) if energy.ndim else 1.0


def compute_step1_sensitivity(element, line_label, energy_keV=None, xrl=None, source_options=None, tube_spectrum=None):
    if xrl is None:
        xrl, _exc = load_xraylib()
    notes = []
    line_const_for_cs, xraylib_line_name_cs, line_family, mapping_note = xraylib_line_from_template(
        line_label,
        element=element,
        energy_keV=energy_keV,
        xrl=xrl,
    )
    line_const_for_radrate = xraylib_radrate_line_from_template(line_label, line_const_for_cs, xrl)
    xraylib_line_name_for_radrate = xraylib_line_name(line_const_for_radrate, xrl)
    if mapping_note:
        notes.append(mapping_note)
    _shell_code, shell_family = xraylib_shell_from_template_line(line_family or line_label, xrl)
    if line_const_for_cs is None:
        return {
            "line_code": None,
            "shell": "",
            "energy": parse_float_text(energy_keV),
            "fluorescence_yield": 1.0,
            "line_rate": 1.0,
            "detector_efficiency": 1.0,
            "tube_weight": 1.0,
            "tube_spectrum": tube_spectrum,
            "sensitivity_factor": 0.0,
            "valid_line": False,
            "xraylib_line_used": "",
            "notes": notes,
        }
    theoretical_energy = parse_float_text(energy_keV)
    z = _xraylib_atomic_number(xrl, element) if xrl is not None else 0
    if z > 0 and line_const_for_cs is not None:
        try:
            theoretical_energy = float(xrl.LineEnergy(z, line_const_for_cs))
        except Exception:
            pass
    shell_family = shell_family or line_family
    fluorescence_yield, warning = get_fluorescence_yield(element, shell_family, xrl)
    if warning:
        notes.append(warning)
    line_rate, warning = get_line_rate(
        element,
        line_const_for_cs,
        xrl,
        line_label=line_label,
        line_name=xraylib_line_name_cs,
        line_const_for_radrate=line_const_for_radrate,
        line_name_for_radrate=xraylib_line_name_for_radrate,
    )
    if warning:
        notes.append(warning)
    display_label = _template_line_display_label(element, line_label)
    if xraylib_line_name_cs or xraylib_line_name_for_radrate:
        notes.append(f"{display_label}: CS line = {xraylib_line_name_cs}; RadRate line = {xraylib_line_name_for_radrate}")
    efficiency = detector_efficiency(theoretical_energy, source_options=source_options)
    if tube_spectrum is None and source_options is not None:
        tube_spectrum = calculate_xray_tube_spectrum(
            getattr(source_options, "tube_anode", DEFAULT_TUBE_ANODE),
            getattr(source_options, "tube_maximum_energy_kev", DEFAULT_TUBE_MAXIMUM_ENERGY_KEV),
            model=getattr(source_options, "tube_spectrum_model", DEFAULT_TUBE_SPECTRUM_MODEL),
            correction_exponent=getattr(source_options, "tube_kramers_correction_exponent", DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT),
            source_options=source_options,
        )
    tube_weight = _tube_spectrum_weight_at_energy(theoretical_energy, tube_spectrum)
    if tube_weight <= 0:
        notes.append(f"Tube continuum is zero at {format_fp_number(theoretical_energy)} keV for {element} {line_label}.")
        tube_weight = 1.0
    sensitivity = fluorescence_yield * line_rate * efficiency * tube_weight
    if sensitivity <= 0:
        sensitivity = 1.0
        notes.append(f"Neutral sensitivity factor used for {element} {line_label}.")
    if xraylib_line_name_cs:
        notes.append(f"{_template_line_display_label(element, line_label)} -> {xraylib_line_name_cs}")
    return {
        "line_code": line_const_for_cs,
        "shell": shell_family,
        "energy": theoretical_energy,
        "fluorescence_yield": fluorescence_yield,
        "line_rate": line_rate,
        "detector_efficiency": efficiency,
        "tube_weight": tube_weight,
        "tube_spectrum": tube_spectrum,
        "sensitivity_factor": sensitivity,
        "valid_line": True,
        "xraylib_line_used": xraylib_line_name_for_radrate or xraylib_line_name_cs,
        "notes": notes,
    }


def compute_quant_fp_step1(source_rows, xrl, source_options=None):
    logger = logging.getLogger(__name__)
    summary = {}
    details = []
    notes = [
        "Standardless quantitative analysis.",
        "Step 1 correction only: fluorescence yield, line rate and detector efficiency.",
        "Matrix effects are not corrected.",
        "Multiple lines for the same element are summed after correction.",
    ]
    tube_spectrum = None
    excitable_cache = {}
    tube_emax = getattr(source_options, "tube_maximum_energy_kev", DEFAULT_TUBE_MAXIMUM_ENERGY_KEV) if source_options is not None else DEFAULT_TUBE_MAXIMUM_ENERGY_KEV
    if source_options is not None:
        tube_spectrum = calculate_xray_tube_spectrum(
            getattr(source_options, "tube_anode", DEFAULT_TUBE_ANODE),
            getattr(source_options, "tube_maximum_energy_kev", DEFAULT_TUBE_MAXIMUM_ENERGY_KEV),
            model=getattr(source_options, "tube_spectrum_model", DEFAULT_TUBE_SPECTRUM_MODEL),
            correction_exponent=getattr(source_options, "tube_kramers_correction_exponent", DEFAULT_TUBE_KRAMERS_CORRECTION_EXPONENT),
            source_options=source_options,
        )
        notes.extend(tube_spectrum.get("notes", []))
    for source in source_rows:
        label = source.get("label", "")
        element, line = parse_xrf_label(label)
        if not element or not line:
            logger.debug("Skipping source row without element/line: %s", label)
            continue
        template_line = str(source.get("line", "") or "").strip()
        if not template_line:
            template_line = label
            notes.append(f"Missing template line for {element} {line}; using legacy label parsing.")
        z = _xraylib_atomic_number(xrl, element) if xrl is not None else 0
        if z <= 0:
            logger.debug("Skipping source row with invalid element %s", element)
            continue
        energy = parse_float_text(source.get("energy", ""))
        mapped_line_code, mapped_line_name, mapped_family, mapping_note = xraylib_line_from_template(
            template_line,
            element=element,
            energy_keV=energy,
            xrl=xrl,
        )
        if mapping_note:
            notes.append(mapping_note)
        line_family = mapped_family or line[:1]
        excitable = excitable_cache.get((z, line_family))
        if excitable is None:
            excitable = get_excitable_lines_for_element(z, tube_emax, xrl)
            excitable_cache[(z, line_family)] = excitable
            if excitable.get("notes"):
                logger.debug("Excitable lines for Z=%s: %s", z, "; ".join(excitable["notes"]))
        if line_family not in excitable.get("line_families", set()):
            logger.debug(
                "Skipping non-excitable line %s for element %s at tube Emax %s keV",
                line_family,
                element,
                tube_emax,
            )
            continue
        area = parse_float_text(source.get("area", ""))
        if area is None or area <= 0:
            continue
        factors = compute_step1_sensitivity(element, template_line, energy, xrl, source_options, tube_spectrum=tube_spectrum)
        if not factors.get("valid_line", True):
            logger.debug("Skipping invalid xraylib line %s for element %s", template_line, element)
            continue
        notes.extend(factors.get("notes", []))
        sensitivity = factors.get("sensitivity_factor", 1.0) or 1.0
        corrected = float(area) / sensitivity
        file_name = source.get("file_name", "Current spectrum")
        detail = {
            "file_name": file_name,
            "element": element,
            "line": line_family,
            "template_line": template_line,
            "xraylib_line_used": factors.get("xraylib_line_used", ""),
            "area": float(area),
            "fluorescence_yield": factors.get("fluorescence_yield", 1.0),
            "line_rate": factors.get("line_rate", 1.0),
            "detector_efficiency": factors.get("detector_efficiency", 1.0),
            "tube_weight": factors.get("tube_weight", 1.0),
            "sensitivity_factor": sensitivity,
            "corrected_intensity": corrected,
        }
        details.append(detail)
        key = (file_name, element)
        entry = summary.setdefault(key, {
            "file_name": file_name,
            "element": element,
            "lines": [],
            "total_area": 0.0,
            "corrected_intensity": 0.0,
        })
        if line not in entry["lines"]:
            entry["lines"].append(line_family)
        entry["total_area"] += float(area)
        entry["corrected_intensity"] += corrected

    totals = {}
    for entry in summary.values():
        totals[entry["file_name"]] = totals.get(entry["file_name"], 0.0) + entry["corrected_intensity"]

    summary_rows = []
    for entry in summary.values():
        total = totals.get(entry["file_name"], 0.0)
        corrected = entry["corrected_intensity"]
        summary_rows.append({
            "file_name": entry["file_name"],
            "element": entry["element"],
            "lines_used": "+".join(entry["lines"]),
            "total_area": entry["total_area"],
            "corrected_intensity": corrected,
            "relative_percent": 100.0 * corrected / total if total > 0 else 0.0,
        })
    return summary_rows, details, list(dict.fromkeys(notes))


def table_label_to_plot_label(label):
    text = "" if label is None else str(label).strip()
    if not text:
        return ""
    text = format_plot_label(text)
    text = re.sub(r'([KLM])a(\d*)', r'\1α\2', text)
    text = re.sub(r'([KLM])b(\d*)', r'\1β\2', text)
    return text


def normalize_csv_header(text):
    return re.sub(r"[^a-z0-9]+", "", str(text).strip().lower())


def read_spt_spectrum(fn, shed_value=0.0):
    with open(fn) as fp:
        x = []
        f = []
        for i in range(9):
            fp.readline()

        line = fp.readline()
        d = line.split()
        x0 = parse_spt_float(d[0])
        y0 = parse_spt_float(d[1])
        line = fp.readline()
        d = line.split()
        x1 = parse_spt_float(d[0])
        y1 = parse_spt_float(d[1])

        b = (y1 - y0) / (x1 - x0)
        a = y1 - (b * x1)

        for i in range(5):
            fp.readline()

        for j in range(4095):
            line = fp.readline()
            x.append(a + b * j + shed_value)
            f.append(parse_spt_float(line))

    return x, f

Ui_MainWindow, QMainWindow = loadUiType(BASE_DIR / 'window.ui')
Ui_QBatchWindow, QBatchWindow = loadUiType(BASE_DIR / 'batch.ui')
Ui_QElementsWindow, QElementsWindow = loadUiType(BASE_DIR / 'elements.ui')


_FLOPPY_ICON = None


def _build_floppy_icon():
    global _FLOPPY_ICON
    if _FLOPPY_ICON is not None:
        return _FLOPPY_ICON

    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(QColor("#d2d6dc"), 1))
        painter.setBrush(QColor("#3a3f46"))
        painter.drawRoundedRect(3, 2, 18, 19, 2, 2)

        painter.setBrush(QColor("#e9edf2"))
        painter.drawRect(6, 4, 10, 6)

        painter.setBrush(QColor("#87a0bf"))
        painter.drawRect(7, 12, 10, 6)

        painter.setBrush(QColor("#1f2328"))
        painter.drawRect(8, 5, 2, 4)
        painter.drawRect(12, 5, 2, 4)
    finally:
        painter.end()

    _FLOPPY_ICON = QIcon(pixmap)
    return _FLOPPY_ICON


class NT(NavigationToolbar):
    # only display the buttons we need
    toolitems = (
        #('Home', 'Reset original view', 'home', 'home'),
        #('Back', 'Back to previous view', 'back', 'back'),
        #('Forward', 'Forward to next view', 'forward', 'forward'),
        #(None, None, None, None),
        #('Pan', 'Pan axes with left mouse, zoom with right', 'move', 'pan'),
        #('Zoom', 'Zoom to rectangle', 'zoom_to_rect', 'zoom'),
        #('Subplots', 'Configure subplots', 'subplots', 'configure_subplots'),
        ('Save', 'Save the figure', 'filesave', 'save_figure'),
        (None, None, None, None)
    )

    def _icon(self, name):
        if sys.platform == "darwin" and name == "filesave.png":
            return _build_floppy_icon()
        return super()._icon(name)

    def set_status_bar(self, status_bar):
        self._status_bar = status_bar

    def set_message(self, s):
        set_toolbar_message(self, s, getattr(self, "_status_bar", None))

class HelpW(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        from PyQt5.QtWidgets import (
            QVBoxLayout, QLabel, QPushButton, QFrame
        )
        from PyQt5.QtCore import Qt
        from PyQt5.QtGui import QPixmap

        self.setWindowTitle("About pyXRF")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(12)

        def add_label(text):
            label = QLabel(text)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
            return label

        logo = QLabel()
        logo.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap(str(BASE_DIR / "pyXRF.png"))

        if not pixmap.isNull():
            logo.setPixmap(
                pixmap.scaled(
                    300, 150,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation
                )
            )
            layout.addWidget(logo)

        add_label("<h1>pyXRF</h1>")
        add_label("<b>Version 1.0.0</b>")

        add_label(
            "Python-based software for "
            "X-ray fluorescence spectroscopy"
        )

        add_label(
            "<b>Developed by Vincenzo Palleschi</b><br>"
            "Applied and Laser Spectroscopy Laboratory<br>"
            "ICCOM-CNR, Pisa, Italy"
        )

        add_label(
            "Copyright © 2019–2026 Vincenzo Palleschi"
        )

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setFrameShadow(QFrame.Sunken)
        layout.addWidget(separator)

        add_label(
            "<b>Academic Non-Commercial License "
            "(ANCL) v1.0</b>"
        )

        add_label(
            "Free for scientific research, teaching "
            "and non-commercial use.<br>"
            "Commercial use requires prior written "
            "authorization."
        )

        add_label(
            "<small>The software is provided AS IS, "
            "without warranty of any kind.</small>"
        )

        link = add_label(
            '<a href="https://github.com/Vince1960/pyXRF">'
            'github.com/Vince1960/pyXRF</a>'
        )
        link.setOpenExternalLinks(True)

        button = QPushButton("Close")
        button.clicked.connect(self.accept)
        layout.addWidget(button, alignment=Qt.AlignCenter)


class TubeSpectrumW(QDialog):
    def __init__(self, spectrum, parent=None):
        super().__init__(parent)
        self.spectrum = spectrum or {}
        self.setWindowTitle("X-ray tube spectrum")
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumSize(760, 480)
        self.resize(900, 560)

        layout = QVBoxLayout(self)
        self.fig = Figure()
        self.fig.patch.set_facecolor("white")
        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor("white")
        self.canvas = FigureCanvas(self.fig)
        self.toolbar = NT(self.canvas, self)
        self.toolbar.set_status_bar(None)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)
        self._plot()

    def _plot(self):
        energy = np.asarray(self.spectrum.get("energy_keV", []), dtype=float).reshape(-1)
        intensity = np.asarray(self.spectrum.get("intensity", []), dtype=float).reshape(-1)
        anode = self.spectrum.get("anode", "")
        emax = self.spectrum.get("emax_keV", None)
        model = self.spectrum.get("model", "Kramers")
        exponent = self.spectrum.get("correction_exponent", None)

        self.ax.clear()
        self.ax.plot(energy, intensity, color="tab:blue", linewidth=1.8)
        self.ax.set_xlabel("Energy (keV)")
        self.ax.set_ylabel("Tube emission (normalized intensity)")
        title = "X-ray tube spectrum"
        subtitle_parts = []
        if anode:
            subtitle_parts.append(f"Anode: {anode}")
        if emax is not None:
            subtitle_parts.append(f"Emax: {format_fp_number(emax)} keV")
        if model:
            subtitle_parts.append(f"Model: {model}")
        if model in {"Modified Kramers", "ELIO"} and exponent is not None:
            subtitle_parts.append(f"Exponent: {format_fp_number(exponent)}")
        if subtitle_parts:
            title += "\n" + " | ".join(subtitle_parts)
        self.ax.set_title(title)
        self.ax.grid(True, alpha=0.25)
        self.canvas.draw_idle()

    def set_spectrum(self, spectrum):
        self.spectrum = spectrum or {}
        self._plot()


class OptionsW(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.main = parent
        self.options = getattr(parent, "options", GLOBAL_OPTIONS)
        self.setWindowTitle("Options")
        self.setModal(True)
        self.setMinimumWidth(360)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)

        self.operator_name = QLineEdit()
        self.tube_anode = QLineEdit()
        self.tube_anode.setMaximumWidth(100)
        self.tube_maximum_energy_kev = QLineEdit()
        self.tube_maximum_energy_kev.setMaximumWidth(100)
        self.tube_maximum_energy_kev.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.tube_maximum_energy_kev))
        self.auto_shift = QLineEdit()
        self.auto_shift.setMaximumWidth(100)
        self.auto_shift.setValidator(QDoubleValidator(-1.0e9, 1.0e9, 12, self.auto_shift))
        self.tube_spectrum_model = QComboBox()
        self.tube_spectrum_model.addItems(list(TUBE_SPECTRUM_MODELS))
        self.tube_kramers_correction_exponent = QLineEdit()
        self.tube_kramers_correction_exponent.setMaximumWidth(100)
        self.tube_kramers_correction_exponent.setValidator(QDoubleValidator(-100.0, 100.0, 12, self.tube_kramers_correction_exponent))
        self.last_spectrum_directory = QLineEdit()
        self.last_spectrum_directory.setReadOnly(True)
        self.last_spectrum_directory.setMinimumWidth(240)
        self.elio_header = QLabel("ELIO equivalent instrumental parameters")
        self.elio_header.setStyleSheet("font-weight: bold;")
        self.elio_tube_anode = QLineEdit()
        self.elio_tube_anode.setMaximumWidth(100)
        self.elio_tube_current_ma = QLineEdit()
        self.elio_tube_current_ma.setMaximumWidth(100)
        self.elio_tube_current_ma.setValidator(QDoubleValidator(-1.0e9, 1.0e9, 12, self.elio_tube_current_ma))
        self.elio_tube_window_material = QLineEdit()
        self.elio_tube_window_material.setMaximumWidth(100)
        self.elio_tube_window_thickness_um = QLineEdit()
        self.elio_tube_window_thickness_um.setMaximumWidth(100)
        self.elio_tube_window_thickness_um.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_tube_window_thickness_um))
        self.elio_filter_material = QLineEdit()
        self.elio_filter_material.setMaximumWidth(120)
        self.elio_filter_thickness_um = QLineEdit()
        self.elio_filter_thickness_um.setMaximumWidth(100)
        self.elio_filter_thickness_um.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_filter_thickness_um))
        self.elio_air_path_mm = QLineEdit()
        self.elio_air_path_mm.setMaximumWidth(100)
        self.elio_air_path_mm.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_air_path_mm))
        self.elio_working_distance_mm = QLineEdit()
        self.elio_working_distance_mm.setMaximumWidth(100)
        self.elio_working_distance_mm.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_working_distance_mm))
        self.elio_incident_angle_deg = QLineEdit()
        self.elio_incident_angle_deg.setMaximumWidth(100)
        self.elio_incident_angle_deg.setValidator(QDoubleValidator(0.0, 180.0, 12, self.elio_incident_angle_deg))
        self.elio_takeoff_angle_deg = QLineEdit()
        self.elio_takeoff_angle_deg.setMaximumWidth(100)
        self.elio_takeoff_angle_deg.setValidator(QDoubleValidator(0.0, 180.0, 12, self.elio_takeoff_angle_deg))
        self.elio_detector_composition = QLineEdit()
        self.elio_detector_composition.setMaximumWidth(100)
        self.elio_detector_window_material = QLineEdit()
        self.elio_detector_window_material.setMaximumWidth(100)
        self.elio_detector_window_thickness_um = QLineEdit()
        self.elio_detector_window_thickness_um.setMaximumWidth(100)
        self.elio_detector_window_thickness_um.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_detector_window_thickness_um))
        self.elio_silicon_detector_thickness_um = QLineEdit()
        self.elio_silicon_detector_thickness_um.setMaximumWidth(100)
        self.elio_silicon_detector_thickness_um.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_silicon_detector_thickness_um))
        self.elio_detector_dead_layer_um = QLineEdit()
        self.elio_detector_dead_layer_um.setMaximumWidth(100)
        self.elio_detector_dead_layer_um.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_detector_dead_layer_um))
        self.elio_detector_area_mm2 = QLineEdit()
        self.elio_detector_area_mm2.setMaximumWidth(100)
        self.elio_detector_area_mm2.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_detector_area_mm2))
        self.elio_detector_noise_eV = QLineEdit()
        self.elio_detector_noise_eV.setMaximumWidth(100)
        self.elio_detector_noise_eV.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_detector_noise_eV))
        self.elio_detector_fano_factor = QLineEdit()
        self.elio_detector_fano_factor.setMaximumWidth(100)
        self.elio_detector_fano_factor.setValidator(QDoubleValidator(0.0, 10.0, 12, self.elio_detector_fano_factor))
        self.elio_pileup_factor = QLineEdit()
        self.elio_pileup_factor.setMaximumWidth(100)
        self.elio_pileup_factor.setValidator(QDoubleValidator(-1.0e9, 1.0e9, 16, self.elio_pileup_factor))
        self.elio_spectrometer_zero_keV = QLineEdit()
        self.elio_spectrometer_zero_keV.setMaximumWidth(100)
        self.elio_spectrometer_zero_keV.setValidator(QDoubleValidator(-1.0e9, 1.0e9, 12, self.elio_spectrometer_zero_keV))
        self.elio_spectrometer_gain_keV_ch = QLineEdit()
        self.elio_spectrometer_gain_keV_ch.setMaximumWidth(100)
        self.elio_spectrometer_gain_keV_ch.setValidator(QDoubleValidator(-1.0e9, 1.0e9, 12, self.elio_spectrometer_gain_keV_ch))
        self.elio_maximum_escape_peaks = QLineEdit()
        self.elio_maximum_escape_peaks.setMaximumWidth(100)
        self.elio_maximum_escape_peaks.setValidator(QDoubleValidator(0.0, 100.0, 12, self.elio_maximum_escape_peaks))
        self.elio_flux_photons_s = QLineEdit()
        self.elio_flux_photons_s.setMaximumWidth(100)
        self.elio_flux_photons_s.setValidator(QDoubleValidator(0.0, 1.0e30, 12, self.elio_flux_photons_s))
        self.elio_acquisition_time_s = QLineEdit()
        self.elio_acquisition_time_s.setMaximumWidth(100)
        self.elio_acquisition_time_s.setValidator(QDoubleValidator(0.0, 1.0e9, 12, self.elio_acquisition_time_s))
        self.elio_secondary_excitation = QCheckBox("Secondary excitation")
        self.elio_tertiary_excitation = QCheckBox("Tertiary excitation")
        self.elio_montecarlo_correction = QCheckBox("MonteCarlo correction")
        self.show_tube_spectrum_btn = QPushButton("Show Tube Spectrum")
        self.show_tube_spectrum_btn.clicked.connect(self.show_tube_spectrum)
        self.fix_line_energy = QCheckBox("Fix line energy")
        self.fix_gaussian_width = QCheckBox("Fix Width")
        self.gaussian_width = QLineEdit()
        self.gaussian_width.setMaximumWidth(100)

        form.addRow("Operator name", self.operator_name)
        form.addRow("Tube anode", self.tube_anode)
        form.addRow("Tube maximum energy (keV)", self.tube_maximum_energy_kev)
        form.addRow("Tube spectrum model", self.tube_spectrum_model)
        form.addRow("Modified Kramers correction exponent", self.tube_kramers_correction_exponent)
        form.addRow(self.elio_header)
        elio_grid = QGridLayout()
        elio_grid.setHorizontalSpacing(14)
        elio_grid.setVerticalSpacing(8)
        elio_grid.setColumnStretch(1, 1)
        elio_grid.setColumnStretch(3, 1)
        elio_grid.setColumnStretch(5, 1)
        elio_rows = [
            ("ELIO tube anode", self.elio_tube_anode),
            ("ELIO tube current mA", self.elio_tube_current_ma),
            ("ELIO tube window material", self.elio_tube_window_material),
            ("ELIO tube window thickness um", self.elio_tube_window_thickness_um),
            ("ELIO filter material", self.elio_filter_material),
            ("ELIO filter thickness um", self.elio_filter_thickness_um),
            ("ELIO air path mm", self.elio_air_path_mm),
            ("ELIO working distance mm", self.elio_working_distance_mm),
            ("ELIO incident angle deg", self.elio_incident_angle_deg),
            ("ELIO takeoff angle deg", self.elio_takeoff_angle_deg),
            ("ELIO detector composition", self.elio_detector_composition),
            ("ELIO detector window material", self.elio_detector_window_material),
            ("ELIO detector window thickness um", self.elio_detector_window_thickness_um),
            ("ELIO silicon detector thickness um", self.elio_silicon_detector_thickness_um),
            ("ELIO detector dead layer um", self.elio_detector_dead_layer_um),
            ("ELIO detector area mm2", self.elio_detector_area_mm2),
            ("ELIO detector noise eV", self.elio_detector_noise_eV),
            ("ELIO detector Fano factor", self.elio_detector_fano_factor),
            ("ELIO pileup factor", self.elio_pileup_factor),
            ("ELIO spectrometer zero keV", self.elio_spectrometer_zero_keV),
            ("ELIO spectrometer gain keV/ch", self.elio_spectrometer_gain_keV_ch),
            ("ELIO maximum escape peaks", self.elio_maximum_escape_peaks),
            ("ELIO flux photons/s", self.elio_flux_photons_s),
            ("ELIO acquisition time s", self.elio_acquisition_time_s),
        ]
        for elio_index, (label_text, widget) in enumerate(elio_rows):
            column_group = elio_index % 3
            row_group = elio_index // 3
            label = QLabel(label_text)
            label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
            elio_grid.addWidget(label, row_group, column_group * 2)
            elio_grid.addWidget(widget, row_group, column_group * 2 + 1)
        elio_toggle_rows = [
            self.elio_secondary_excitation,
            self.elio_tertiary_excitation,
            self.elio_montecarlo_correction,
        ]
        base_index = len(elio_rows)
        for offset, widget in enumerate(elio_toggle_rows):
            elio_index = base_index + offset
            column_group = elio_index % 3
            row_group = elio_index // 3
            elio_grid.addWidget(widget, row_group, column_group * 2, 1, 2)
        elio_container = QWidget()
        elio_container.setLayout(elio_grid)
        form.addRow(elio_container)
        form.addRow(self.show_tube_spectrum_btn)
        form.addRow(self.fix_line_energy)
        width_row = QHBoxLayout()
        width_row.addWidget(self.fix_gaussian_width)
        width_row.addWidget(self.gaussian_width)
        width_row.addStretch(1)
        form.addRow(width_row)
        form.addRow("AutoShift", self.auto_shift)
        form.addRow("Last spectrum directory", self.last_spectrum_directory)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply)
        buttons.accepted.connect(self.accept_and_apply)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self.apply_values)
        layout.addWidget(buttons)

        self.reload_from_options()

    def reload_from_options(self):
        self.operator_name.setText(self.options.operator_name)
        self.tube_anode.setText(self.options.tube_anode)
        self.tube_maximum_energy_kev.setText(f"{float(self.options.tube_maximum_energy_kev):.12g}")
        self.auto_shift.setText(f"{float(getattr(self.options, 'auto_shift', DEFAULT_AUTO_SHIFT)):.12g}")
        model = _normalize_tube_spectrum_model(self.options.tube_spectrum_model)
        index = self.tube_spectrum_model.findText(model)
        self.tube_spectrum_model.setCurrentIndex(index if index >= 0 else 0)
        self.tube_kramers_correction_exponent.setText(f"{float(self.options.tube_kramers_correction_exponent):.12g}")
        current_dir = ""
        if self.main is not None:
            current_dir = _normalize_directory_text(getattr(self.main, "last_spectrum_directory", ""))
        if not current_dir:
            current_dir = _get_last_spectrum_directory_state(self.options)
        self.last_spectrum_directory.setText(current_dir)
        self.elio_tube_anode.setText(str(getattr(self.options, "elio_tube_anode", ELIO_DEFAULTS["tube_anode"])))
        self.elio_tube_current_ma.setText(f"{float(getattr(self.options, 'elio_tube_current_ma', ELIO_DEFAULTS['tube_current_ma'])):.12g}")
        self.elio_tube_window_material.setText(str(getattr(self.options, "elio_tube_window_material", ELIO_DEFAULTS["tube_window_material"])))
        self.elio_tube_window_thickness_um.setText(f"{float(getattr(self.options, 'elio_tube_window_thickness_um', ELIO_DEFAULTS['tube_window_thickness_um'])):.12g}")
        filter_material_value = getattr(self.options, "elio_filter_material", ELIO_DEFAULTS["filter_material"])
        filter_material_text = "" if filter_material_value is None else str(filter_material_value).strip()
        self.elio_filter_material.setText("None" if not filter_material_text or filter_material_text.lower() in {"none", "no", "nofilter", "no filter"} else filter_material_text)
        self.elio_filter_thickness_um.setText(f"{float(getattr(self.options, 'elio_filter_thickness_um', ELIO_DEFAULTS['filter_thickness_um'])):.12g}")
        self.elio_air_path_mm.setText(f"{float(getattr(self.options, 'elio_air_path_mm', ELIO_DEFAULTS['air_path_mm'])):.12g}")
        self.elio_working_distance_mm.setText(f"{float(getattr(self.options, 'elio_working_distance_mm', ELIO_DEFAULTS['working_distance_mm'])):.12g}")
        self.elio_incident_angle_deg.setText(f"{float(getattr(self.options, 'elio_incident_angle_deg', ELIO_DEFAULTS['incident_angle_deg'])):.12g}")
        self.elio_takeoff_angle_deg.setText(f"{float(getattr(self.options, 'elio_takeoff_angle_deg', ELIO_DEFAULTS['takeoff_angle_deg'])):.12g}")
        self.elio_detector_composition.setText(str(getattr(self.options, "elio_detector_composition", ELIO_DEFAULTS["detector_composition"])))
        self.elio_detector_window_material.setText(str(getattr(self.options, "elio_detector_window_material", ELIO_DEFAULTS["detector_window_material"])))
        self.elio_detector_window_thickness_um.setText(f"{float(getattr(self.options, 'elio_detector_window_thickness_um', ELIO_DEFAULTS['detector_window_thickness_um'])):.12g}")
        self.elio_silicon_detector_thickness_um.setText(f"{float(getattr(self.options, 'elio_silicon_detector_thickness_um', ELIO_DEFAULTS['silicon_detector_thickness_um'])):.12g}")
        self.elio_detector_dead_layer_um.setText(f"{float(getattr(self.options, 'elio_detector_dead_layer_um', ELIO_DEFAULTS['detector_dead_layer_um'])):.12g}")
        self.elio_detector_area_mm2.setText(f"{float(getattr(self.options, 'elio_detector_area_mm2', ELIO_DEFAULTS['detector_area_mm2'])):.12g}")
        self.elio_detector_noise_eV.setText(f"{float(getattr(self.options, 'elio_detector_noise_eV', ELIO_DEFAULTS['detector_noise_eV'])):.12g}")
        self.elio_detector_fano_factor.setText(f"{float(getattr(self.options, 'elio_detector_fano_factor', ELIO_DEFAULTS['detector_fano_factor'])):.12g}")
        self.elio_pileup_factor.setText(f"{float(getattr(self.options, 'elio_pileup_factor', ELIO_DEFAULTS['pileup_factor'])):.12g}")
        self.elio_spectrometer_zero_keV.setText(f"{float(getattr(self.options, 'elio_spectrometer_zero_keV', ELIO_DEFAULTS['spectrometer_zero_keV'])):.12g}")
        self.elio_spectrometer_gain_keV_ch.setText(f"{float(getattr(self.options, 'elio_spectrometer_gain_keV_ch', ELIO_DEFAULTS['spectrometer_gain_keV_ch'])):.12g}")
        self.elio_maximum_escape_peaks.setText(f"{int(getattr(self.options, 'elio_maximum_escape_peaks', ELIO_DEFAULTS['maximum_escape_peaks']))}")
        self.elio_flux_photons_s.setText(f"{float(getattr(self.options, 'elio_flux_photons_s', ELIO_DEFAULTS['flux_photons_s'])):.12g}")
        self.elio_acquisition_time_s.setText(f"{float(getattr(self.options, 'elio_acquisition_time_s', ELIO_DEFAULTS['acquisition_time_s'])):.12g}")
        self.elio_secondary_excitation.setChecked(bool(getattr(self.options, "elio_secondary_excitation", ELIO_DEFAULTS["secondary_excitation"])))
        self.elio_tertiary_excitation.setChecked(bool(getattr(self.options, "elio_tertiary_excitation", ELIO_DEFAULTS["tertiary_excitation"])))
        self.elio_montecarlo_correction.setChecked(bool(getattr(self.options, "elio_montecarlo_correction", ELIO_DEFAULTS["montecarlo_correction"])))
        self.fix_line_energy.setChecked(self.options.fix_line_energy)
        self.fix_gaussian_width.setChecked(self.options.fix_gaussian_width)
        self.gaussian_width.setText(f"{float(self.options.fixed_gaussian_width):.12g}")

    def apply_values(self):
        tube_energy_value = parse_float_text(self.tube_maximum_energy_kev.text())
        if tube_energy_value is None:
            QMessageBox.warning(self, "Options", "Tube maximum energy (keV) must be a valid number.")
            return False
        auto_shift_value = parse_float_text(self.auto_shift.text())
        if auto_shift_value is None:
            QMessageBox.warning(self, "Options", "AutoShift must be a valid number.")
            return False
        exponent_value = parse_float_text(self.tube_kramers_correction_exponent.text())
        if exponent_value is None:
            QMessageBox.warning(self, "Options", "Tube Kramers correction exponent must be a valid number.")
            return False
        width_value = parse_float_text(self.gaussian_width.text())
        if width_value is None:
            QMessageBox.warning(self, "Options", "Width must be a valid number.")
            return False
        elio_tube_current_ma = parse_float_text(self.elio_tube_current_ma.text())
        elio_tube_window_thickness_um = parse_float_text(self.elio_tube_window_thickness_um.text())
        elio_filter_thickness_um = parse_float_text(self.elio_filter_thickness_um.text())
        elio_air_path_mm = parse_float_text(self.elio_air_path_mm.text())
        elio_working_distance_mm = parse_float_text(self.elio_working_distance_mm.text())
        elio_incident_angle_deg = parse_float_text(self.elio_incident_angle_deg.text())
        elio_takeoff_angle_deg = parse_float_text(self.elio_takeoff_angle_deg.text())
        elio_detector_composition = self.elio_detector_composition.text().strip()
        elio_detector_window_thickness_um = parse_float_text(self.elio_detector_window_thickness_um.text())
        elio_silicon_detector_thickness_um = parse_float_text(self.elio_silicon_detector_thickness_um.text())
        elio_detector_dead_layer_um = parse_float_text(self.elio_detector_dead_layer_um.text())
        elio_detector_area_mm2 = parse_float_text(self.elio_detector_area_mm2.text())
        elio_detector_noise_eV = parse_float_text(self.elio_detector_noise_eV.text())
        elio_detector_fano_factor = parse_float_text(self.elio_detector_fano_factor.text())
        elio_pileup_factor = parse_float_text(self.elio_pileup_factor.text())
        elio_spectrometer_zero_keV = parse_float_text(self.elio_spectrometer_zero_keV.text())
        elio_spectrometer_gain_keV_ch = parse_float_text(self.elio_spectrometer_gain_keV_ch.text())
        elio_maximum_escape_peaks = parse_float_text(self.elio_maximum_escape_peaks.text())
        elio_flux_photons_s = parse_float_text(self.elio_flux_photons_s.text())
        elio_acquisition_time_s = parse_float_text(self.elio_acquisition_time_s.text())
        if any(value is None for value in [
            elio_tube_current_ma,
            elio_tube_window_thickness_um,
            elio_filter_thickness_um,
            elio_air_path_mm,
            elio_working_distance_mm,
            elio_incident_angle_deg,
            elio_takeoff_angle_deg,
            elio_detector_window_thickness_um,
            elio_silicon_detector_thickness_um,
            elio_detector_dead_layer_um,
            elio_detector_area_mm2,
            elio_detector_noise_eV,
            elio_detector_fano_factor,
            elio_pileup_factor,
            elio_spectrometer_zero_keV,
            elio_spectrometer_gain_keV_ch,
            elio_maximum_escape_peaks,
            elio_flux_photons_s,
            elio_acquisition_time_s,
        ]):
            QMessageBox.warning(self, "Options", "One or more ELIO parameters must be valid numbers.")
            return False
        self.options.operator_name = self.operator_name.text().strip()
        self.options.tube_anode = _normalize_tube_anode(self.tube_anode.text())
        self.options.tube_maximum_energy_kev = tube_energy_value
        self.options.tube_spectrum_model = _normalize_tube_spectrum_model(self.tube_spectrum_model.currentText())
        self.options.tube_kramers_correction_exponent = exponent_value
        self.options.auto_shift = auto_shift_value
        self.options.elio_tube_anode = _normalize_tube_anode(self.elio_tube_anode.text())
        self.options.elio_tube_current_ma = elio_tube_current_ma
        self.options.elio_tube_window_material = self.elio_tube_window_material.text().strip()
        self.options.elio_tube_window_thickness_um = elio_tube_window_thickness_um
        self.options.elio_filter_material = _normalize_elio_filter_material(self.elio_filter_material.text())
        self.options.elio_filter_thickness_um = elio_filter_thickness_um
        self.options.elio_air_path_mm = elio_air_path_mm
        self.options.elio_working_distance_mm = elio_working_distance_mm
        self.options.elio_incident_angle_deg = elio_incident_angle_deg
        self.options.elio_takeoff_angle_deg = elio_takeoff_angle_deg
        self.options.elio_detector_composition = elio_detector_composition
        self.options.elio_detector_window_material = self.elio_detector_window_material.text().strip()
        self.options.elio_detector_window_thickness_um = elio_detector_window_thickness_um
        self.options.elio_silicon_detector_thickness_um = elio_silicon_detector_thickness_um
        self.options.elio_detector_dead_layer_um = elio_detector_dead_layer_um
        self.options.elio_detector_area_mm2 = elio_detector_area_mm2
        self.options.elio_detector_noise_eV = elio_detector_noise_eV
        self.options.elio_detector_fano_factor = elio_detector_fano_factor
        self.options.elio_pileup_factor = elio_pileup_factor
        self.options.elio_spectrometer_zero_keV = elio_spectrometer_zero_keV
        self.options.elio_spectrometer_gain_keV_ch = elio_spectrometer_gain_keV_ch
        self.options.elio_maximum_escape_peaks = int(round(elio_maximum_escape_peaks))
        self.options.elio_flux_photons_s = elio_flux_photons_s
        self.options.elio_acquisition_time_s = elio_acquisition_time_s
        self.options.elio_secondary_excitation = self.elio_secondary_excitation.isChecked()
        self.options.elio_tertiary_excitation = self.elio_tertiary_excitation.isChecked()
        self.options.elio_montecarlo_correction = self.elio_montecarlo_correction.isChecked()
        self.options.elio_sample_distance_mm = elio_working_distance_mm
        self.options.elio_atmosphere = "air"
        self.options.elio_detector_type = "SDD"
        self.options.elio_detector_resolution_eV = elio_detector_noise_eV
        self.options.fix_line_energy = self.fix_line_energy.isChecked()
        self.options.fix_gaussian_width = self.fix_gaussian_width.isChecked()
        self.options.fixed_gaussian_width = width_value
        if self.main is not None:
            self.main.fixed_gaussian_width = width_value
            current_dir = _normalize_directory_text(getattr(self.main, "last_spectrum_directory", ""))
            option_dir = _get_last_spectrum_directory_state(self.options)
            if current_dir:
                set_last_spectrum_directory(self.options, current_dir)
            elif option_dir:
                self.main.last_spectrum_directory = option_dir
                set_last_spectrum_directory(self.options, option_dir)
            try:
                self.main.shed.setText(format_template_value(auto_shift_value))
            except Exception:
                pass
        elif _get_last_spectrum_directory_state(self.options):
            set_last_spectrum_directory(self.options, _get_last_spectrum_directory_state(self.options))
        if self.main is not None and hasattr(self.main, "statusBar"):
            self.main.statusBar().showMessage("Options updated", 2000)
        return True

    def accept_and_apply(self):
        if self.apply_values():
            self.accept()

    def show_tube_spectrum(self):
        anode = _normalize_tube_anode(self.tube_anode.text())
        if not anode:
            QMessageBox.warning(self, "Options", "Tube anode is missing or invalid.")
            return
        z_anode = _xraylib_atomic_number(load_xraylib()[0], anode)
        if z_anode <= 0:
            QMessageBox.warning(self, "Options", "Tube anode is not a valid chemical symbol.")
            return

        emax = parse_float_text(self.tube_maximum_energy_kev.text())
        if emax is None or not np.isfinite(emax) or emax <= 1.0:
            QMessageBox.warning(self, "Options", "Tube maximum energy must be numeric and greater than 1 keV.")
            return

        model_text = self.tube_spectrum_model.currentText()
        model = _normalize_tube_spectrum_model(model_text)
        if model_text.strip() and model not in TUBE_SPECTRUM_MODELS:
            QMessageBox.warning(self, "Options", "Tube spectrum model is not recognized.")
            return

        exponent = None
        if model in {"Modified Kramers", "ELIO"}:
            exponent = parse_float_text(self.tube_kramers_correction_exponent.text())
            if exponent is None or not np.isfinite(exponent):
                QMessageBox.warning(self, "Options", "Tube Kramers correction exponent must be a valid number.")
                return

        integer_max = int(math.floor(float(emax)))
        if integer_max < 1:
            QMessageBox.warning(self, "Options", "Tube maximum energy must be greater than 1 keV.")
            return

        energy_grid = np.arange(1.0, integer_max + 1.0, 1.0, dtype=float)
        if not np.isclose(float(emax), float(integer_max)):
            energy_grid = np.append(energy_grid, float(emax))

        spectrum = calculate_xray_tube_spectrum(
            anode,
            emax,
            energy_grid=energy_grid,
            model=model,
            correction_exponent=exponent,
            source_options=self.options,
        )
        if not spectrum.get("energy_keV", np.array([], dtype=float)).size:
            notes = spectrum.get("notes", [])
            message = "Unable to calculate tube spectrum."
            if notes:
                message += "\n\n" + "\n".join(notes)
            QMessageBox.warning(self, "Options", message)
            return

        window = TubeSpectrumW(spectrum, self)
        window.setWindowModality(Qt.WindowModal)
        window.exec_()


class TemplateW(QDialog):
    columns = ["Energy (keV)", "Label", "Fit Energy (keV)", "Area", "Height", "Width"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main = parent
        self.setWindowTitle("Template")
        self.setMinimumSize(640, 320)
        self.resize(640, 320)

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, len(self.columns))
        self.table.setHorizontalHeaderLabels(self.columns)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(72)
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.resizeSection(0, 74)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.resizeSection(1, 75)
        for col, width in ((2, 84), (3, 90), (4, 90), (5, 84)):
            header.setSectionResizeMode(col, QHeaderView.Fixed)
            header.resizeSection(col, width)
        self.clear_row_btn = QPushButton("Clear Row")
        self.clear_fit_btn = QPushButton("Clear Fit")
        self.clear_btn = QPushButton("Clear")
        self.load_btn = QPushButton("Load Template")
        self.apply_btn = QPushButton("Apply Template")
        self.save_csv_btn = QPushButton("Save CSV")
        self.close_btn = QPushButton("Close")
        self.clear_row_btn.clicked.connect(self.clear_row)
        self.clear_fit_btn.clicked.connect(self.clear_fit)
        self.clear_btn.clicked.connect(self.clear_all)
        self.load_btn.clicked.connect(self.load_template)
        self.apply_btn.clicked.connect(self.apply_template)
        self.save_csv_btn.clicked.connect(self.save_csv)
        self.close_btn.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(self.load_btn)
        buttons.addWidget(self.apply_btn)
        buttons.addWidget(self.save_csv_btn)
        buttons.addWidget(self.clear_row_btn)
        buttons.addWidget(self.clear_fit_btn)
        buttons.addWidget(self.clear_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.close_btn)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self):
        rows = list(getattr(self.main, "template_rows", []) or [])
        self.table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = [
                format_template_value(item.energy),
                format_template_value(item.label_for_table),
                format_template_value(item.fit_energy),
                format_template_value(item.area),
                format_template_value(item.height),
                self.main._template_row_width_text(item),
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                elif col != 1:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, col, cell)

    def clear_row(self):
        if self.main is None:
            return
        rows = sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True)
        if not rows:
            return
        self.main.remove_template_rows(rows)
        self.refresh()

    def clear_all(self):
        if self.main is None:
            return
        self.main.clear_template_rows()
        self.refresh()

    def clear_fit(self):
        if self.main is None:
            return
        rows = list(getattr(self.main, "template_rows", []) or [])
        if not rows:
            return
        for row in rows:
            row.fit_energy = ""
            row.area = ""
            row.height = ""
            row.width = ""
        self.refresh()

    def save_csv(self):
        if self.main is None:
            return
        default_path = str(BASE_DIR / "template.csv")
        filename, _ = QFileDialog.getSaveFileName(self, "Save Template CSV", default_path, "CSV (*.csv);;All (*.*)")
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
        self.main.save_template_csv(filename)

    def load_template(self):
        if self.main is None:
            return
        self.main.load_template_from_csv_dialog()

    def apply_template(self):
        if self.main is None:
            return
        if self.main.apply_template_to_current_spectrum():
            self.refresh()

    def closeEvent(self, event):
        if getattr(self.main, "template_window", None) is self:
            self.main.template_window = None
        event.accept()


class QuantFPW(QDialog):
    columns = [
        "File name",
        "Element",
        "Line",
        "Area",
        "Correction factor",
        "Corrected intensity",
        "Relative %",
    ]

    def __init__(self, rows, notes, parent=None):
        super().__init__(parent)
        self.rows = list(rows or [])
        self.notes = list(notes or [])
        self.setWindowTitle("Quantitative FP analysis")
        self.setMinimumSize(820, 420)
        self.resize(900, 460)

        layout = QVBoxLayout(self)
        message = QLabel(
            "Quantitative FP analysis - relative elemental concentrations determined without external calibration standards."
        )
        message.setWordWrap(True)
        layout.addWidget(message)

        self.table = QTableWidget(0, len(self.columns))
        self.table.setHorizontalHeaderLabels(self.columns)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)

        if self.notes:
            self.notes_label = QLabel("Notes: " + "; ".join(dict.fromkeys(self.notes)))
            self.notes_label.setWordWrap(True)
            layout.addWidget(self.notes_label)

        buttons = QHBoxLayout()
        self.save_csv_btn = QPushButton("Save CSV")
        self.save_excel_btn = QPushButton("Save Excel")
        self.close_btn = QPushButton("Close")
        self.save_csv_btn.clicked.connect(self.save_csv)
        self.save_excel_btn.clicked.connect(self.save_excel)
        self.close_btn.clicked.connect(self.close)
        buttons.addWidget(self.save_csv_btn)
        buttons.addWidget(self.save_excel_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.close_btn)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self):
        self.table.setRowCount(len(self.rows))
        for row_idx, row in enumerate(self.rows):
            values = [
                row.get("file_name", ""),
                row.get("element", ""),
                row.get("line", ""),
                format_fp_number(row.get("area", "")),
                format_fp_number(row.get("correction_factor", "")),
                format_fp_number(row.get("corrected_intensity", "")),
                format_fp_number(row.get("relative_percent", "")),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col >= 3:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row_idx, col, item)

    def save_csv(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Quantitative FP CSV",
            str(BASE_DIR / "quant_fp.csv"),
            "CSV (*.csv);;All (*.*)",
        )
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
        try:
            with open(filename, "w", newline="", encoding="utf-8") as fp:
                writer = csv.writer(fp)
                writer.writerow(self.columns)
                for row in self.rows:
                    writer.writerow([
                        row.get("file_name", ""),
                        row.get("element", ""),
                        row.get("line", ""),
                        row.get("area", ""),
                        row.get("correction_factor", ""),
                        row.get("corrected_intensity", ""),
                        row.get("relative_percent", ""),
                    ])
                if self.notes:
                    writer.writerow([])
                    writer.writerow(["Notes", "; ".join(dict.fromkeys(self.notes))])
        except Exception as exc:
            QMessageBox.warning(self, "Quantitative FP", f"Unable to save CSV:\n{exc}")

    def save_excel(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Quantitative FP Excel",
            str(BASE_DIR / "quant_fp.xlsx"),
            "Excel (*.xlsx)",
        )
        if not filename:
            return
        if not filename.lower().endswith(".xlsx"):
            filename += ".xlsx"
        try:
            from openpyxl import Workbook
        except Exception:
            QMessageBox.warning(self, "Quantitative FP", "openpyxl is not available.")
            return
        try:
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "QuantFP"
            sheet.append(self.columns)
            for row in self.rows:
                sheet.append([
                    row.get("file_name", ""),
                    row.get("element", ""),
                    row.get("line", ""),
                    row.get("area", ""),
                    row.get("correction_factor", ""),
                    row.get("corrected_intensity", ""),
                    row.get("relative_percent", ""),
                ])
            if self.notes:
                sheet.append([])
                sheet.append(["Notes", "; ".join(dict.fromkeys(self.notes))])
            workbook.save(filename)
        except Exception as exc:
            QMessageBox.warning(self, "Quantitative FP", f"Unable to save Excel:\n{exc}")


class QuantFPStep1W(QDialog):
    summary_columns = [
        "File name",
        "Element",
        "Lines used",
        "Total area",
        "Corrected intensity",
        "Relative %",
    ]
    detail_columns = [
        "File name",
        "Element",
        "Line",
        "xraylib line used",
        "Area",
        "Fluorescence yield",
        "Line rate",
        "Detector efficiency",
        "Sensitivity factor",
        "Corrected intensity",
    ]

    def __init__(self, summary_rows, detail_rows, notes, parent=None):
        super().__init__(parent)
        self.summary_rows = list(summary_rows or [])
        self.detail_rows = list(detail_rows or [])
        filtered_notes = []
        excluded_notes = {
            "Standardless quantitative analysis.",
            "Step 1 correction only: fluorescence yield, line rate and detector efficiency.",
            "Step 1 corrections only : fluorescence yield. line rate and detector efficiency.",
        }
        for note in list(dict.fromkeys(notes or [])):
            if note in excluded_notes:
                continue
            filtered_notes.append(note)
        self.notes = filtered_notes
        self.setWindowTitle("Quantitative FP Step 1")
        self.setMinimumSize(980, 520)
        self.resize(1080, 600)

        layout = QVBoxLayout(self)

        self.tabs = QTabWidget()
        self.summary_table = QTableWidget(0, len(self.summary_columns))
        self.summary_table.setHorizontalHeaderLabels(self.summary_columns)
        self.summary_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.summary_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.summary_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.summary_table.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(self.summary_table, "Summary")

        self.detail_table = QTableWidget(0, len(self.detail_columns))
        self.detail_table.setHorizontalHeaderLabels(self.detail_columns)
        self.detail_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.detail_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.detail_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.detail_table.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(self.detail_table, "Details")
        layout.addWidget(self.tabs)

        if self.notes:
            notes_label = QLabel("Notes: " + "; ".join(self.notes))
            notes_label.setWordWrap(True)
            layout.addWidget(notes_label)

        buttons = QHBoxLayout()
        self.save_csv_btn = QPushButton("Save CSV")
        self.save_excel_btn = QPushButton("Save Excel")
        self.close_btn = QPushButton("Close")
        self.save_csv_btn.clicked.connect(self.save_csv)
        self.save_excel_btn.clicked.connect(self.save_excel)
        self.close_btn.clicked.connect(self.close)
        buttons.addWidget(self.save_csv_btn)
        buttons.addWidget(self.save_excel_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.close_btn)
        layout.addLayout(buttons)
        self.refresh()

    def _set_table_row(self, table, row_idx, values):
        for col, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            if col >= 3:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(row_idx, col, item)

    def refresh(self):
        self.summary_table.setRowCount(len(self.summary_rows))
        for row_idx, row in enumerate(self.summary_rows):
            self._set_table_row(self.summary_table, row_idx, [
                row.get("file_name", ""),
                row.get("element", ""),
                row.get("lines_used", ""),
                format_fp_number(row.get("total_area", "")),
                format_fp_number(row.get("corrected_intensity", "")),
                format_fp_number(row.get("relative_percent", "")),
            ])
        self.detail_table.setRowCount(len(self.detail_rows))
        for row_idx, row in enumerate(self.detail_rows):
            self._set_table_row(self.detail_table, row_idx, [
                row.get("file_name", ""),
                row.get("element", ""),
                row.get("line", ""),
                row.get("xraylib_line_used", ""),
                format_fp_number(row.get("area", "")),
                format_fp_number(row.get("fluorescence_yield", "")),
                format_fp_number(row.get("line_rate", "")),
                format_fp_number(row.get("detector_efficiency", "")),
                format_fp_number(row.get("sensitivity_factor", "")),
                format_fp_number(row.get("corrected_intensity", "")),
            ])

    def save_csv(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Quantitative FP Step 1 CSV",
            str(BASE_DIR / "quant_fp_step1.csv"),
            "CSV (*.csv);;All (*.*)",
        )
        if not filename:
            return
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
        try:
            with open(filename, "w", newline="", encoding="utf-8") as fp:
                writer = csv.writer(fp)
                writer.writerow(["Summary"])
                writer.writerow(self.summary_columns)
                for row in self.summary_rows:
                    writer.writerow([
                        row.get("file_name", ""),
                        row.get("element", ""),
                        row.get("lines_used", ""),
                        row.get("total_area", ""),
                        row.get("corrected_intensity", ""),
                        row.get("relative_percent", ""),
                    ])
                writer.writerow([])
                writer.writerow(["Details"])
                writer.writerow(self.detail_columns)
                for row in self.detail_rows:
                    writer.writerow([
                        row.get("file_name", ""),
                        row.get("element", ""),
                        row.get("line", ""),
                        row.get("xraylib_line_used", ""),
                        row.get("area", ""),
                        row.get("fluorescence_yield", ""),
                        row.get("line_rate", ""),
                        row.get("detector_efficiency", ""),
                        row.get("sensitivity_factor", ""),
                        row.get("corrected_intensity", ""),
                    ])
                if self.notes:
                    writer.writerow([])
                    writer.writerow(["Notes"])
                    for note in self.notes:
                        writer.writerow([note])
        except Exception as exc:
            QMessageBox.warning(self, "Quantitative FP Step 1", f"Unable to save CSV:\n{exc}")

    def save_excel(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Quantitative FP Step 1 Excel",
            str(BASE_DIR / "quant_fp_step1.xlsx"),
            "Excel (*.xlsx)",
        )
        if not filename:
            return
        if not filename.lower().endswith(".xlsx"):
            filename += ".xlsx"
        try:
            from openpyxl import Workbook
        except Exception:
            QMessageBox.warning(
                self,
                "Quantitative FP Step 1",
                "openpyxl is not available. CSV export is still available.",
            )
            return
        try:
            workbook = Workbook()
            summary_sheet = workbook.active
            summary_sheet.title = "Summary"
            summary_sheet.append(self.summary_columns)
            for row in self.summary_rows:
                summary_sheet.append([
                    row.get("file_name", ""),
                    row.get("element", ""),
                    row.get("lines_used", ""),
                    row.get("total_area", ""),
                    row.get("corrected_intensity", ""),
                    row.get("relative_percent", ""),
                ])
            detail_sheet = workbook.create_sheet(title="Details")
            detail_sheet.append(self.detail_columns)
            for row in self.detail_rows:
                detail_sheet.append([
                    row.get("file_name", ""),
                    row.get("element", ""),
                    row.get("line", ""),
                    row.get("xraylib_line_used", ""),
                    row.get("area", ""),
                    row.get("fluorescence_yield", ""),
                    row.get("line_rate", ""),
                    row.get("detector_efficiency", ""),
                    row.get("sensitivity_factor", ""),
                    row.get("corrected_intensity", ""),
                ])
            if self.notes:
                notes_sheet = workbook.create_sheet(title="Notes")
                for note in self.notes:
                    notes_sheet.append([note])
            workbook.save(filename)
        except Exception as exc:
            QMessageBox.warning(self, "Quantitative FP Step 1", f"Unable to save Excel:\n{exc}")


class ElementsW(QElementsWindow, Ui_QElementsWindow):
    def __init__(self, parent=None):
        super(ElementsW, self).__init__(parent)
        self.main = parent
        self.setupUi(self)
        self.gridLayout.setContentsMargins(10, 10, 10, 10)
        self.gridLayout.setSpacing(8)
        self.setWindowTitle("Identifications")
        self.setModal(False)
        self.setWindowModality(Qt.NonModal)
        self.tabEl.cellDoubleClicked.connect(self.elclick)
        self.refresh()

    def _populate_table(self):
        line_t=[["Atn"],["Element"],["K","1","1"],["K","1","2"],["K","2","1"],["L","1","1"],["L","1","2"],["L","2","1"],["L","2","2"],["L","3","1"],["M","1","1"]]
        data = getattr(self.main, "xrf_data", {"DataXRF": []})
        energy_clicked = float(getattr(self.main, "energy_clicked", 0.0))
        size = len(data["DataXRF"])
        self.tabEl.setHorizontalHeaderLabels(['Element', 'Distance'])
        self.tabEl.setVerticalHeaderLabels([" "])
        self.tabEl.setRowCount(0)
        for i in range(0, size, 1):
            delta = abs(float(data["DataXRF"][i]["Energy"]) - energy_clicked)
            ty = int(data['DataXRF'][i]['Line'])
            Element = data['DataXRF'][i]['Element']

            if line_t[ty][1] == "1":
                al = "\u03B1"
            elif line_t[ty][1] == "2":
                al = "\u03B2"
            else:
                al = "\u03B3"

            annstr = Element + " " + line_t[ty][0] + al + line_t[ty][2]

            if delta < 0.5:
                currentRowCount = self.tabEl.rowCount()
                self.tabEl.insertRow(currentRowCount)
                label_item = QTableWidgetItem(annstr)
                label_item.setData(Qt.UserRole, float(data["DataXRF"][i]["Energy"]))
                self.tabEl.setItem(currentRowCount, 0, label_item)
                self.tabEl.setItem(currentRowCount, 1, QTableWidgetItem(str(round(delta, 3))))
        self.tabEl.sortItems(1)

    def refresh(self):
        energy_clicked = float(getattr(self.main, "energy_clicked", 0.0))
        self.setWindowTitle(f"Identifications - {format_fp_number(energy_clicked)} keV")
        self._populate_table()
        self.tabEl.show()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if getattr(self.main, "identifications_window", None) is self:
            self.main.identifications_window = None
        event.accept()

        
    def elclick(self,row,column):
        label_item = self.tabEl.item(row,0)
        if label_item is None:
            return
        setel= label_item.text()
        energy = label_item.data(Qt.UserRole)
        u=setel.split()
        main.comboBox.setCurrentText(u[0])
        ident = {
            "label_for_plot": format_plot_label(setel),
            "label_for_table": format_table_label(setel),
            "energy": None,
        }
        try:
            ident["energy"] = float(energy)
        except Exception:
            ident["energy"] = None
        main.current_identification = ident
        main.current_identifications = [ident]
        pending_row = getattr(main, "pending_template_row", None)
        if pending_row is not None:
            old_xlim, old_ylim = main._template_snapshot_limits()
            prev_autoscale = main.ax.get_autoscale_on()
            main.ax.set_autoscale_on(False)
            try:
                if ident.get("label_for_plot"):
                    main.assign_label_to_template_row(
                        pending_row,
                        ident.get("label_for_plot", ""),
                        ident.get("label_for_table", ""),
                    )
                    main._template_sorted_rows()
                    if main.template_window is not None:
                        main.template_window.refresh()
                    main._template_refresh_window()
                    main.canvas.draw_idle()
                else:
                    QMessageBox.information(main, "Assign", "No valid identification is currently selected.")
            finally:
                main.ax.set_xlim(old_xlim[0], old_xlim[1])
                main.ax.set_ylim(old_ylim[0], old_ylim[1])
                main.ax.set_autoscale_on(prev_autoscale)
                main.pending_template_row = None
            self.close()
            return
        main.Find()
        self.close()
                
class BatchW(QBatchWindow, Ui_QBatchWindow):
    def __init__(self, parent=None):
        super(BatchW, self).__init__(parent)
        self.setupUi(self)
        self.gridLayout.setContentsMargins(10, 10, 10, 10)
        self.gridLayout.setSpacing(8)
        list_palette = self.listW.palette()
        list_palette.setColor(QPalette.Base, QColor(255, 255, 255))
        list_palette.setColor(QPalette.Window, QColor(255, 255, 255))
        list_palette.setColor(QPalette.Text, QColor(0, 0, 0))
        list_palette.setColor(QPalette.WindowText, QColor(0, 0, 0))
        self.listW.setPalette(list_palette)
        self.setWindowTitle("Batch Convert")
        self.Load.clicked.connect(self.Loa)
        self.Save.clicked.connect(self.Sav)
        self.Clear.clicked.connect(self.Cl)
        self.Clos.clicked.connect(self.Clo)
        
    def Loa(self):
        options = QFileDialog.Options()
        options |= QFileDialog.DontUseNativeDialog
        parent = self.parent()
        start_dir = parent._spectrum_dialog_start_dir() if parent is not None and hasattr(parent, "_spectrum_dialog_start_dir") else os.getcwd()
        fileName, _ = QFileDialog.getOpenFileNames(self, "Choose Spectrum File", start_dir, "Spectra (*.txt *.dat *.spt *.*)", options=options)
        if not fileName:
            return
        self.listW.addItems(fileName)
        main = parent
        if main is not None and fileName:
            options_obj = getattr(main, "options", None)
            view_obj = getattr(main, "view_preferences", GLOBAL_VIEW_PREFERENCES)
            if hasattr(main, "_set_last_spectrum_directory"):
                main._set_last_spectrum_directory(os.path.dirname(os.path.abspath(fileName[0])))
            elif _update_last_spectrum_directory_for_file(options_obj, fileName[0]):
                pass
            if _get_last_spectrum_directory_state(options_obj):
                try:
                    save_app_preferences(options_obj, view_obj)
                except Exception:
                    pass
        
    def Sav(self):
        options = QFileDialog.Options()
        options |= QFileDialog.DontUseNativeDialog
        saveDir = QFileDialog.getExistingDirectory(self, options=options)
        if not saveDir:
            return
        for ind in range(len(self.listW)):
            filenam=self.listW.item(ind).text()
            x, f, calibration = read_spt_spectrum_for_conversion(filenam)
            x0, y0, x1, y1 = calibration
                
            if self.MCA.isChecked():
                newfilename=saveDir+"/"+Path(filenam).stem+".mca"
                ptw=Path(newfilename)               
                with open(ptw,'w') as fo:
                    fo.write("<<PMCA SPECTRUM>>\n")
                    fo.write("TAG - live data\n")
                    fo.write("DESCRIPTION -\n")
                    fo.write("GAIN - 2\n")
                    fo.write("THRESHOLD - 0\n")
                    fo.write("LIVE_MODE - 0\n")
                    fo.write("PRESET TIME - 90\n")
                    fo.write("LIVE TIME - 85\n")
                    fo.write("REAL TIME - 90\n")
                    fo.write("START TIME - 1/1/2019 10:20:48\n")
                    fo.write("SERIAL NUMBER - 2225\n")
                    fo.write("<<CALIBRATION>>\n")
                    fo.write("LABEL - Channel\n")
                    fo.write(str(x0)+" "+str(y0)+"\n")
                    fo.write(str(x1)+" "+str(y1)+"\n")
                    fo.write("<<DATA>>\n")
                    for j in range(4095):
                        fo.write(str(int(f[j]))+"\n")
                    fo.write("<<END>>\n")
                          
            if self.XY.isChecked():
                newfilename=saveDir+"/"+Path(filenam).stem+".txt"
                ptw=Path(newfilename)               
                with open(ptw,'w') as fo:
                    for j in range(4095):
                        fo.write(f"{x[j]} {f[j]}\n")
                fo.close()
        
    def Cl(self):
        self.listW.clear()
        
    def Clo(self):
        self.close()


def read_spt_spectrum_for_conversion(filename):
    """Read the calibration and channel data used by batch conversion.

    SPT files are whitespace-delimited, so decimal commas remain part of each
    numeric token and are handled by the same parser as single-file opening.
    """
    with open(filename) as fp:
        for _ in range(9):
            fp.readline()
        x0, y0 = (parse_spt_float(value) for value in fp.readline().split())
        x1, y1 = (parse_spt_float(value) for value in fp.readline().split())
        slope = (y1 - y0) / (x1 - x0)
        intercept = y1 - slope * x1
        for _ in range(5):
            fp.readline()
        values = [parse_spt_float(fp.readline()) for _ in range(4095)]
    energies = [intercept + slope * channel for channel in range(4095)]
    return energies, values, (x0, y0, x1, y1)

class Main(QMainWindow, Ui_MainWindow):
    def __init__(self, ):
        super(Main, self).__init__()
        self.setupUi(self)
        self._ensure_edit_menu()
        self.options = GLOBAL_OPTIONS
        self.view_preferences = GLOBAL_VIEW_PREFERENCES
        ini_last_spectrum_directory = _read_current_ini_last_spectrum_directory(INI_PATH)
        if ini_last_spectrum_directory and not _normalize_directory_text(getattr(self.options, "last_spectrum_directory", "")):
            set_last_spectrum_directory(self.options, ini_last_spectrum_directory)
        self.last_spectrum_directory = _get_last_spectrum_directory_state(self.options)
        if not self.last_spectrum_directory:
            self.last_spectrum_directory = _normalize_directory_text(getattr(self.options, "last_spectrum_directory", DEFAULT_LAST_SPECTRUM_DIRECTORY))
        set_last_spectrum_directory(self.options, self.last_spectrum_directory)
        self.restore_last_spectrum_directory()
        self.fixed_gaussian_width = self.options.fixed_gaussian_width
        self.template_rows = []
        self.template_marker_lines = []
        self.template_window = None
        self.identifications_window = None
        self.fit_overlay_lines = []
        self.fit_results = []
        self.quant_multiple_fit_rows = []
        self.quant_window = None
        self.quant_step1_window = None
        self.spectrum_records = []
        self.spectrum_records_by_id = {}
        self.spectrum_id_by_line = {}
        self._spectrum_id_counter = 0
        self.spectrum_lines = []
        self.current_identification = None
        self.current_identifications = []
        self.pending_template_row = None
        self.active_spectrum_id = None
        self.active_spectrum_line = None
        self.active_spectrum_x = np.array([], dtype=float)
        self.active_spectrum_y = np.array([], dtype=float)
        self.gridLayout.setContentsMargins(10, 10, 10, 10)
        self.gridLayout.setSpacing(8)
        self.mplvl.setContentsMargins(8, 8, 8, 8)
        with open(BASE_DIR / "xrf.json", "r") as read_file:
            self.xrf_data = json.load(read_file)
        self.energy_clicked = 0.0
        self.xin = 0.0
        self.yin = 0.0
        self._suppress_next_release = False
        self._suppress_next_release_button = None
        self.fig = Figure()
        self.fig.patch.set_facecolor("white")
        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor("white")
        self.fig.subplots_adjust(left=0.07, bottom=0.1, right=0.97, top=0.97, wspace=0, hspace=0)
        try:
            self.mplspect.currentRowChanged.connect(self._on_spectrum_list_current_row_changed)
        except Exception:
            pass
        self.canvas = FigureCanvas(self.fig)
        self._fit_curve_clear_block = 0
        self.fit_curve_timer = QTimer(self)
        self.fit_curve_timer.setSingleShot(True)
        self.fit_curve_timer.timeout.connect(self.clear_fit_curves)
        self.cid=self.fig.canvas.mpl_connect('button_press_event', self.onclick)
        self.fig.canvas.mpl_connect('button_release_event', self.onrelease)
        self.fig.canvas.mpl_connect("motion_notify_event", self.onmove)
        self.ax.callbacks.connect("xlim_changed", self._on_view_limits_changed)
        self.ax.callbacks.connect("ylim_changed", self._on_view_limits_changed)
        self.toolbar = NT(self.canvas, self.frame)
        self.toolbar.set_status_bar(self.statusBar())
        self.ax.format_coord = lambda x, y: ""
        self.mplvl.addWidget(self.canvas)
        self.populate()
        self._apply_saved_view_preferences()
        self.setWindowTitle("PyXRF")
        self.statusBar().showMessage('pyXRF - (c) 2019 ALS Lab.')      
        self.actionOpen.triggered.connect(self.Apri)
        self.actionAdd.triggered.connect(self.Aggiungi)
        self.actionClear.triggered.connect(self.Cancella)
        self.actionBatch.triggered.connect(self.Batch)
        self.actionOptions.triggered.connect(self.Options)
        self.actionTemplate.triggered.connect(self.Template)
        self.actionExit.triggered.connect(self.Esci)
        self.actionAbout.triggered.connect(self.About)
        self.actionFitSingle = QAction("Fit Curve", self)
        self.actionFitSingle.setStatusTip("Fit visible template lines with Gaussian profiles")
        self.actionFitSingle.triggered.connect(self.FitSingle)
        self.menuUtils.addAction(self.actionFitSingle)
        self.actionMultipleFit = QAction("Multiple Fit", self)
        self.actionMultipleFit.setStatusTip("Fit all loaded spectra with the current template and export results to Excel")
        self.actionMultipleFit.triggered.connect(self.MultipleFit)
        try:
            self.menuUtils.insertAction(self.separator, self.actionMultipleFit)
        except Exception:
            self.menuUtils.addAction(self.actionMultipleFit)
        self.actionQuantFP = QAction("Quantitative FP", self)
        self.actionQuantFP.setStatusTip("Estimate relative composition from fitted template peak areas")
        self.actionQuantFP.triggered.connect(self.QuantFP)
        self.actionQuantFPStep1 = QAction("Quantitative Analysis", self)
        self.actionQuantFPStep1.setStatusTip("Run xraylib-based quantitative analysis from fitted peak areas")
        self.actionQuantFPStep1.triggered.connect(self.QuantFPStep1)
        self.menuUtils.addAction(self.actionQuantFPStep1)
        self._add_toolbar_analysis_buttons()
        self.comboBox.activated.connect(self.Find)
        self.comboBox_2.currentIndexChanged.connect(self.changescale)
        self.checkBox.stateChanged.connect(self.changegrid) 
        self.checkBox_2.stateChanged.connect(self.changegrid) 
        self.plus.clicked.connect(self.piu)
        self.minus.clicked.connect(self.meno)
        self.up.clicked.connect(self.goup)
        self.down.clicked.connect(self.godown)
        self.Resetsh.clicked.connect(self.Rsh)
        self.Resetsc.clicked.connect(self.Rsc)
        self.FullX.clicked.connect(self.Fx)
        self.FullY.clicked.connect(self.Fy)
        self.Full.clicked.connect(self.Fxy)
        self.Del.clicked.connect(self.dels)
        self.nola.clicked.connect(self.clr)
        self.assignButton.clicked.connect(self.Assign)
        self.VisibleOff.clicked.connect(self.voff)
        self.Rt.toggled.connect(self.Rit)
        self.Tp.toggled.connect(self.Tpp)
        self.mplspect.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.Average.clicked.connect(self.avg)
        self.SetMain = QPushButton("Swap Spectra", self.frame_2)
        self.SetMain.setGeometry(QRect(1, 30, 85, 25))
        self.SetMain.setFont(QFont("", 7))
        self.SetMain.clicked.connect(self.set_to_main)
        self.cpick.clicked.connect(self.color_picker)
        self.Rem.clicked.connect(self.rem)
        self.anno=[]
        self.br=[]
        self.oldScale = getattr(self.view_preferences, "scale", "Linear")
        self.shed.setText(format_template_value(getattr(self.options, "auto_shift", DEFAULT_AUTO_SHIFT)))

    def _ensure_edit_menu(self):
        menubar = getattr(self, "menubar", None) or self.menuBar()
        menu_edit = getattr(self, "menuEdit", None)
        action_options = getattr(self, "actionOptions", None)
        if action_options is not None:
            try:
                action_options.setMenuRole(QAction.NoRole)
            except Exception:
                pass
            try:
                action_options.setShortcut(QKeySequence("Ctrl+,"))
            except Exception:
                pass
        if menubar is None or menu_edit is None:
            return
        try:
            menu_edit.menuAction().setVisible(True)
        except Exception:
            pass
        if menu_edit.menuAction() not in menubar.actions():
            file_menu = getattr(self, "menuFile", None)
            file_action = file_menu.menuAction() if file_menu is not None else None
            if file_action is not None and file_action in menubar.actions():
                menubar.insertAction(file_action, menu_edit.menuAction())
            else:
                menubar.addAction(menu_edit.menuAction())
        if action_options is not None and action_options not in menu_edit.actions():
            menu_edit.addAction(action_options)

    def _add_toolbar_analysis_buttons(self):
        self.toolbar_fit_button = QPushButton("Fit")
        self.toolbar_multiple_fit_button = QPushButton("Multiple Fit")
        self.toolbar_quantitative_analysis_button = QPushButton("Quantitative Analysis")
        buttons = [
            (self.toolbar_fit_button, "Run Fit Curve", self.FitSingle),
            (self.toolbar_multiple_fit_button, "Run Multiple Fit", self.MultipleFit),
            (self.toolbar_quantitative_analysis_button, "Run Quantitative Analysis", self.QuantFPStep1),
        ]
        icon_size = self.toolbar.iconSize()
        min_height = max(24, icon_size.height() + 6)
        self.toolbar_analysis_buttons = []
        for button, tooltip, callback in buttons:
            button.setToolTip(tooltip)
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.NoFocus)
            button.setMinimumHeight(min_height)
            button.clicked.connect(callback)
            self.toolbar.addWidget(button)
            self.toolbar_analysis_buttons.append(button)
        try:
            self.frame.setMaximumWidth(16777215)
            self.frame.setMinimumWidth(max(self.frame.minimumWidth(), self.toolbar.sizeHint().width() + 24))
        except Exception:
            pass

    def QuantitativeFit(self):
        QMessageBox.information(self, "Quantitative Fit", "Not implemented yet")

                
    def clr(self):
        for a in self.anno:
            try:
                a.remove()
            except:
                pass

        if (len(self.br) !=0):
            for d in self.br:
                d.remove()

        self.canvas.draw()
        self.anno=[]
        self.br=[]
    
    def _remove_artist_safely(self, artist):
        if artist is None:
            return
        try:
            artist.remove()
        except Exception:
            pass

    def rem(self):
        anno_indices = []
        containers_to_remove = []
        removed_patch_ids = set()
        Elem=self.comboBox.currentText()
                
        for g,a in enumerate(self.anno):
            if (a.get_text().split()[0] == Elem):
                a.set_text(" ")
                anno_indices.append(g)
                xp,yp = a.get_position()
                for container_index, u in enumerate(self.br):
                    patches = getattr(u, "patches", u)
                    for patch in patches:
                        try:
                            hu = patch.get_x() + patch.get_width() / 2.0
                        except Exception:
                            continue
                        if hu == xp:
                            containers_to_remove.append(container_index)
                            patch_id = id(patch)
                            if patch_id not in removed_patch_ids:
                                self._remove_artist_safely(patch)
                                removed_patch_ids.add(patch_id)
                            break
        
        for h in reversed(anno_indices):
            try:
                artist = self.anno.pop(h)
            except Exception:
                continue
            self._remove_artist_safely(artist)
      
        hd=np.unique(containers_to_remove)
        for dd in reversed(hd):  
            try:
                self.br.pop(dd)
            except Exception:
                pass

        self.comboBox.setCurrentText("")
        self.canvas.draw()
            
    def changescale(self):
        scale = self.comboBox_2.currentText()
        if scale not in {"Sqrt", "Linear", "Log"}:
            scale = "Linear"
        self.view_preferences.scale = scale
        self.oldScale = scale
        with self._suspend_fit_curve_clearing():
            self.ax.set_yscale("log" if scale == "Log" else "linear")
            self._refresh_all_spectrum_displays(scale=scale)
            self._refresh_fit_overlay_display(scale=scale)
            self._refresh_template_visuals_for_scale()
            self.autos()
        self.canvas.draw()

    def _current_scale(self):
        try:
            scale = self.comboBox_2.currentText()
        except Exception:
            scale = ""
        if scale not in {"Sqrt", "Linear", "Log"}:
            scale = getattr(self.view_preferences, "scale", "Linear")
        return scale if scale in {"Sqrt", "Linear", "Log"} else "Linear"

    def _scale_y_for_display(self, y_linear, scale=None):
        scale = self._current_scale() if scale is None else scale
        values = np.asarray(y_linear, dtype=float).reshape(-1)
        if scale == "Sqrt":
            return np.sqrt(np.abs(values))
        return np.array(values, dtype=float, copy=True)

    def _next_spectrum_id(self, file_path):
        self._spectrum_id_counter += 1
        base = Path(file_path).name if file_path else "spectrum"
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_") or "spectrum"
        return f"{base}__{self._spectrum_id_counter:04d}"

    def _unique_display_name(self, file_path):
        base = Path(file_path).name if file_path else "Spectrum"
        existing = {record.display_name for record in getattr(self, "spectrum_records", [])}
        if base not in existing:
            return base
        index = 2
        while True:
            candidate = f"{base} ({index})"
            if candidate not in existing:
                return candidate
            index += 1

    def _spectrum_record_for_line(self, line):
        if line is None:
            return None
        spectrum_id = getattr(line, "spectrum_id", None) or self.spectrum_id_by_line.get(line)
        if spectrum_id is None:
            return None
        return self.spectrum_records_by_id.get(spectrum_id)

    def _spectrum_record_for_row(self, row_index):
        return self._spectrum_record_for_line(self._spectrum_line_for_row(row_index))

    def _active_spectrum_record(self):
        spectrum_id = getattr(self, "active_spectrum_id", None)
        if not spectrum_id:
            return None
        return self.spectrum_records_by_id.get(spectrum_id)

    def _sync_active_spectrum_arrays(self, record):
        if record is None:
            self.active_spectrum_x = np.array([], dtype=float)
            self.active_spectrum_y = np.array([], dtype=float)
            return
        self.active_spectrum_x = np.asarray(record.x_data, dtype=float)
        self.active_spectrum_y = np.asarray(record.y_linear, dtype=float)

    def _set_active_spectrum_by_id(self, spectrum_id, update_selection=True):
        previous_active_id = getattr(self, "active_spectrum_id", None)
        record = self.spectrum_records_by_id.get(spectrum_id)
        if record is None:
            self.active_spectrum_id = None
            self.active_spectrum_line = None
            for item in list(getattr(self, "spectrum_records", []) or []):
                item.selected = False
            self._sync_active_spectrum_arrays(None)
            logging.getLogger(__name__).error("Unknown spectrum_id %s", spectrum_id)
            return False
        for item in list(getattr(self, "spectrum_records", []) or []):
            item.selected = item.spectrum_id == record.spectrum_id
        self.active_spectrum_id = record.spectrum_id
        self.active_spectrum_line = record.line_artist
        self._sync_active_spectrum_arrays(record)
        if update_selection:
            row = self._record_row_index(record.spectrum_id)
            if row >= 0:
                try:
                    self.mplspect.blockSignals(True)
                    self.mplspect.setCurrentRow(row)
                finally:
                    self.mplspect.blockSignals(False)
        return True

    def _set_active_spectrum_by_row(self, row_index, update_selection=True):
        record = self._spectrum_record_for_row(row_index)
        if record is None:
            self.active_spectrum_id = None
            self.active_spectrum_line = None
            for item in list(getattr(self, "spectrum_records", []) or []):
                item.selected = False
            self._sync_active_spectrum_arrays(None)
            return False
        return self._set_active_spectrum_by_id(record.spectrum_id, update_selection=update_selection)

    def _on_spectrum_list_current_row_changed(self, row_index):
        self._set_active_spectrum_by_row(row_index, update_selection=False)

    def _refresh_spectrum_record_display(self, record, scale=None):
        if record is None:
            return
        scale = self._current_scale() if scale is None else scale
        record.y_display = self._scale_y_for_display(record.y_linear, scale=scale)
        if record.line_artist is not None:
            try:
                record.line_artist.set_ydata(record.y_display)
            except Exception:
                pass
        record.metadata["display_scale"] = scale
        logging.getLogger(__name__).info(
            "Display updated: spectrum_id=%s file=%s scale=%s",
            record.spectrum_id,
            record.file_path,
            scale,
        )

    def _refresh_list_item_for_record(self, record):
        if record is None:
            return
        row = self._record_row_index(getattr(record, "spectrum_id", None))
        if row < 0:
            item = QListWidgetItem(record.display_name)
            item.setForeground(to_qcolor(getattr(record, "color", "black")))
            self.mplspect.addItem(item)
            return
        item = self.mplspect.item(row)
        if item is None:
            item = QListWidgetItem(record.display_name)
            self.mplspect.insertItem(row, item)
        else:
            item.setText(record.display_name)
        item.setForeground(to_qcolor(getattr(record, "color", "black")))

    def _register_spectrum_record(self, file_path, x_data, y_linear, display_name=None, select=True, color=None, source_kind="file", metadata=None):
        x_arr = np.asarray(x_data, dtype=float).reshape(-1)
        y_arr = np.asarray(y_linear, dtype=float).reshape(-1)
        if x_arr.size != y_arr.size:
            n = min(x_arr.size, y_arr.size)
            x_arr = x_arr[:n]
            y_arr = y_arr[:n]
        if display_name is None:
            display_name = self._unique_display_name(file_path)
        spectrum_id = self._next_spectrum_id(file_path)
        display_scale = self._current_scale()
        y_display = self._scale_y_for_display(y_arr, scale=display_scale)
        if color is None:
            color = spectrum_color_for_index(len(self.spectrum_records))
        line_artist = self.ax.plot(x_arr, y_display, linewidth=1, color=color)[0]
        line_artist.set_gid(spectrum_id)
        try:
            setattr(line_artist, "spectrum_id", spectrum_id)
        except Exception:
            pass
        record = SpectrumRecord(
            spectrum_id=spectrum_id,
            file_path=str(file_path or ""),
            display_name=display_name,
            x_data=x_arr,
            y_linear=y_arr,
            y_display=y_display,
            line_artist=line_artist,
            color=color,
            visible=True,
            selected=False,
            source_kind=source_kind,
            metadata=dict(metadata or {}),
        )
        self.spectrum_records.append(record)
        self.spectrum_records_by_id[spectrum_id] = record
        self.spectrum_id_by_line[line_artist] = spectrum_id
        self.spectrum_lines.append(line_artist)
        item = QListWidgetItem(display_name)
        item.setForeground(to_qcolor(color))
        self.mplspect.addItem(item)
        record.metadata["list_row"] = self.mplspect.count() - 1
        logging.getLogger(__name__).info(
            "Registered spectrum: spectrum_id=%s file=%s display=%s",
            spectrum_id,
            file_path,
            display_name,
        )
        if select:
            self._set_active_spectrum_by_id(spectrum_id, update_selection=True)
        return record

    def _spectrum_lines(self):
        return [record.line_artist for record in getattr(self, "spectrum_records", []) if getattr(record, "line_artist", None) is not None]

    def _spectrum_line_for_row(self, row_index):
        records = list(getattr(self, "spectrum_records", []) or [])
        if 0 <= int(row_index) < len(records):
            return records[int(row_index)].line_artist
        return None

    def _set_active_spectrum_line(self, line):
        record = self._spectrum_record_for_line(line)
        if record is None:
            self.active_spectrum_id = None
            self.active_spectrum_line = None
            self._sync_active_spectrum_arrays(None)
            return
        self._set_active_spectrum_by_id(record.spectrum_id, update_selection=True)

    def _active_spectrum_index(self):
        record = self._active_spectrum_record()
        return self._record_row_index(record.spectrum_id) if record is not None else None

    def _main_spectrum_line(self):
        record = self._active_spectrum_record()
        if record is not None and record.line_artist is not None:
            return record.line_artist
        lines = self._spectrum_lines()
        return lines[0] if lines else None

    def _current_spectrum_name(self):
        record = self._active_spectrum_record()
        if record is not None:
            return record.display_name
        return "Current spectrum"

    def _spectrum_y_at_energy_for_line(self, spectrum_line, energy):
        record = self._spectrum_record_for_line(spectrum_line)
        if record is None:
            if spectrum_line is None or not hasattr(spectrum_line, "get_xdata") or not hasattr(spectrum_line, "get_ydata"):
                return 0.0
            xs = np.asarray(spectrum_line.get_xdata(), dtype=float)
            ys = np.asarray(spectrum_line.get_ydata(), dtype=float)
        else:
            xs = np.asarray(record.x_data, dtype=float)
            ys = np.asarray(record.y_display, dtype=float)
        if xs.size == 0 or ys.size == 0:
            return 0.0
        n = min(xs.size, ys.size)
        xs = xs[:n]
        ys = ys[:n]
        order = np.argsort(xs)
        xs = xs[order]
        ys = ys[order]
        return float(np.interp(float(energy), xs, ys, left=ys[0], right=ys[-1]))

    def _active_spectrum_arrays(self):
        record = self._active_spectrum_record()
        if record is None:
            return None, None
        xd = np.asarray(record.x_data, dtype=float)
        yd = np.asarray(record.y_linear, dtype=float)
        if xd.size == 0 or yd.size == 0:
            return None, None
        n = min(xd.size, yd.size)
        if n <= 2:
            return None, None
        xd = xd[:n]
        yd = yd[:n]
        order = np.argsort(xd)
        xd = xd[order]
        yd = yd[order]
        logging.getLogger(__name__).info(
            "Fit source prepared: spectrum_id=%s file=%s points=%s",
            record.spectrum_id,
            record.file_path,
            xd.size,
        )
        return xd, yd

    def get_main_spectrum_y_at_energy(self, energy):
        return self._spectrum_y_at_energy_for_line(self._main_spectrum_line(), energy)

    def _spectrum_y_at_energy(self, energy):
        xd, yd = self._active_spectrum_arrays()
        if xd is None or yd is None:
            return 0.0
        return float(np.interp(float(energy), xd, yd, left=yd[0], right=yd[-1]))

    def _refresh_template_visuals_for_scale(self):
        if not self.template_rows:
            return
        line = self._main_spectrum_line()
        if line is None:
            return
        for row in self.template_rows:
            row.spectrum_line = line
            self._sync_template_row_visual(row)

    def _refresh_all_spectrum_displays(self, scale=None):
        logger = logging.getLogger(__name__)
        for record in list(getattr(self, "spectrum_records", []) or []):
            self._refresh_spectrum_record_display(record, scale=scale)
            logger.info("Display refresh: spectrum_id=%s mode=%s", record.spectrum_id, scale or self._current_scale())
        active = self._active_spectrum_record()
        if active is not None:
            self._sync_active_spectrum_arrays(active)

    def _fit_display_y_for_linear(self, y_linear, scale=None):
        scale = self._current_scale() if scale is None else scale
        values = np.asarray(y_linear, dtype=float).reshape(-1)
        if scale == "Sqrt":
            return np.sqrt(np.maximum(values, 0.0))
        if scale == "Log":
            return np.maximum(values, np.finfo(float).tiny)
        return np.array(values, dtype=float, copy=True)

    def _refresh_fit_overlay_display(self, scale=None):
        if not getattr(self, "fit_overlay_lines", None):
            return
        scale = self._current_scale() if scale is None else scale
        for line in list(self.fit_overlay_lines):
            if line is None:
                continue
            raw_y = getattr(line, "fit_y_linear", None)
            if raw_y is None:
                continue
            try:
                line.set_ydata(self._fit_display_y_for_linear(raw_y, scale=scale))
            except Exception:
                pass

    def _record_row_index(self, spectrum_id):
        for idx, record in enumerate(list(getattr(self, "spectrum_records", []) or [])):
            if getattr(record, "spectrum_id", None) == spectrum_id:
                return idx
        return -1

    def Find(self):
        data = self.xrf_data
        size=len(data['DataXRF'])
        El=self.comboBox.currentText()
        En=[]
        KL=[]
        selected_identifications = []
        minx=self.ax.axes.get_xlim()[0]
        maxx=self.ax.axes.get_xlim()[1]
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)

        def register_identification(label, energy):
            label_for_plot = format_plot_label(label)
            label_for_table = format_table_label(label_for_plot)
            if not label_for_plot:
                return
            try:
                energy = float(energy)
            except (TypeError, ValueError):
                return
            selected_identifications.append({
                "label_for_plot": label_for_plot,
                "label_for_table": label_for_table,
                "energy": energy,
            })

        xd, yd = self._active_spectrum_arrays()
        if xd is None or yd is None:
            QMessageBox.warning(self, "Find", "No valid active spectrum is available.")
            self.ax.set_autoscale_on(prev_autoscale)
            return
        if len(xd) != len(yd) or len(yd) <= 2:
            QMessageBox.warning(self, "Find", "The active spectrum is invalid or too short.")
            self.ax.set_autoscale_on(prev_autoscale)
            return
        
        for i in range(0,size,1):  
            if(data["DataXRF"][i]["Element"] == El):           
                En.append(float(data['DataXRF'][i]['Energy']))
                KL.append(float(data['DataXRF'][i]['Line']))
        xxe=[]
        yye=[]
        sum_pairs={}
        sum_mid_done=set()
        id=-1
        for e in En:
            id=id+1
            if (minx < e < maxx):
                mx = float(self.get_main_spectrum_y_at_energy(e))
                label_y = mx + self._yellow_label_offset()
                if (mx > 0):
                    line_t=[["Atn"],["Element"],["K","1","1"],["K","1","2"],["K","2","1"],["L","1","1"],["L","1","2"],["L","2","1"],["L","2","2"],["L","3","1"],["M","1","1"]]              

                    if line_t[int(KL[id])][1] == "1":
                        al="$\u03B1_"
                    elif line_t[int(KL[id])][1] == "2":
                        al="$\u03B2_"
                    else:
                        al="$\u03B3_"

                    annstr=El+" "+line_t[int(KL[id])][0]+al+line_t[int(KL[id])][2]+"$"

                    if (self.Man.isChecked()):
                        if (int(line_t[int(KL[id])][2]) < 2):
                            xxe.append(float(e))
                            yye.append(float(mx))
                            annstr = format_plot_label(annstr)
                            arr = matplotlib.text.Annotation(annstr,xy=[float(e), label_y], xycoords='data',fontsize=12)
                            self.anno.append(arr)
                            self.ax.add_artist(arr)
                            register_identification(annstr, float(e))
                            if (self.Sum.isChecked()):
                                sum_key=(line_t[int(KL[id])][0], line_t[int(KL[id])][2])
                                sum_family=line_t[int(KL[id])][1]
                                sum_pos=float(e)*2.
                                sum_mx = float(self.get_main_spectrum_y_at_energy(sum_pos))
                                sum_label_y = sum_mx + self._yellow_label_offset()
                                xxe.append(sum_pos)
                                yye.append(sum_mx)
                                annstr = El +" \u03A3"
                                annstr = format_plot_label(annstr)
                                arr = matplotlib.text.Annotation(annstr,xy=[sum_pos, sum_label_y], xycoords='data',fontsize=12)
                                self.anno.append(arr)
                                self.ax.add_artist(arr)
                                register_identification(annstr, sum_pos)
                                sum_pairs.setdefault(sum_key, {})[sum_family] = sum_pos
                                if ("1" in sum_pairs[sum_key]) and ("2" in sum_pairs[sum_key]) and (sum_key not in sum_mid_done):
                                    mid_pos=(sum_pairs[sum_key]["1"] + sum_pairs[sum_key]["2"]) / 2.
                                    mid_mx = float(self.get_main_spectrum_y_at_energy(mid_pos))
                                    mid_label_y = mid_mx + self._yellow_label_offset()
                                    xxe.append(mid_pos)
                                    yye.append(mid_mx)
                                    annstr = El +" \u03A3"
                                    annstr = format_plot_label(annstr)
                                    arr = matplotlib.text.Annotation(annstr,xy=[mid_pos, mid_label_y], xycoords='data',fontsize=12)
                                    self.anno.append(arr)
                                    self.ax.add_artist(arr)
                                    register_identification(annstr, mid_pos)
                                    sum_mid_done.add(sum_key)
                        if (self.Esc.isChecked()):
                            esc_pos=float(e)-1.74
                            esc_mx = float(self.get_main_spectrum_y_at_energy(esc_pos))
                            esc_label_y = esc_mx + self._yellow_label_offset()
                            xxe.append(esc_pos)
                            yye.append(esc_mx)
                            annstr = El +" esc"
                            annstr = format_plot_label(annstr)
                            arr = matplotlib.text.Annotation(annstr,xy=[esc_pos, esc_label_y], xycoords='data',fontsize=12)
                            self.anno.append(arr)
                            self.ax.add_artist(arr)
                            register_identification(annstr, esc_pos)
                    else:
                        xxe.append(float(e))
                        yye.append(float(mx))
                        annstr = format_plot_label(annstr)
                        arr = matplotlib.text.Annotation(annstr,xy=[float(e), label_y], xycoords='data',fontsize=12)
                        self.anno.append(arr)
                        self.ax.add_artist(arr)
                        register_identification(annstr, float(e))
                        if (self.Sum.isChecked()):
                            sum_key=(line_t[int(KL[id])][0], line_t[int(KL[id])][2])
                            sum_family=line_t[int(KL[id])][1]
                            sum_pos=float(e)*2.
                            sum_mx = float(self.get_main_spectrum_y_at_energy(sum_pos))
                            sum_label_y = sum_mx + self._yellow_label_offset()
                            xxe.append(sum_pos)
                            yye.append(sum_mx)
                            annstr = El +" \u03A3"
                            annstr = format_plot_label(annstr)
                            arr = matplotlib.text.Annotation(annstr,xy=[sum_pos, sum_label_y], xycoords='data',fontsize=12)
                            self.anno.append(arr)
                            self.ax.add_artist(arr)
                            register_identification(annstr, sum_pos)
                            sum_pairs.setdefault(sum_key, {})[sum_family] = sum_pos
                            if ("1" in sum_pairs[sum_key]) and ("2" in sum_pairs[sum_key]) and (sum_key not in sum_mid_done):
                                mid_pos=(sum_pairs[sum_key]["1"] + sum_pairs[sum_key]["2"]) / 2.
                                mid_mx = float(self.get_main_spectrum_y_at_energy(mid_pos))
                                mid_label_y = mid_mx + self._yellow_label_offset()
                                xxe.append(mid_pos)
                                yye.append(mid_mx)
                                annstr = El +" \u03A3"
                                annstr = format_plot_label(annstr)
                                arr = matplotlib.text.Annotation(annstr,xy=[mid_pos, mid_label_y], xycoords='data',fontsize=12)
                                self.anno.append(arr)
                                self.ax.add_artist(arr)
                                register_identification(annstr, mid_pos)
                                sum_mid_done.add(sum_key)
                        if (self.Esc.isChecked()):
                            esc_pos=float(e)-1.74
                            esc_mx = float(self.get_main_spectrum_y_at_energy(esc_pos))
                            esc_label_y = esc_mx + self._yellow_label_offset()
                            xxe.append(esc_pos)
                            yye.append(esc_mx)
                            annstr = El +" esc"
                            annstr = format_plot_label(annstr)
                            arr = matplotlib.text.Annotation(annstr,xy=[esc_pos, esc_label_y], xycoords='data',fontsize=12)
                            self.anno.append(arr)
                            self.ax.add_artist(arr)
                            register_identification(annstr, esc_pos)
                 
        bx=self.ax.bar(xxe,yye,width=0.035, color='y')
        self.br.append(bx)
        if selected_identifications:
            self.current_identifications = selected_identifications
            self.current_identification = selected_identifications[0]
        else:
            self.current_identifications = []
            self.current_identification = None
        self.ax.set_xlim(old_xlim[0], old_xlim[1])
        self.ax.set_ylim(old_ylim[0], old_ylim[1])
        self.ax.set_autoscale_on(prev_autoscale)
        self.canvas.draw()

    def onclick(self,event):
        shift_pressed = self._event_shift_pressed(event)
        if shift_pressed and event.xdata is not None:
            self._suppress_next_release = True
            self._suppress_next_release_button = event.button
            if event.button == 1:
                self.add_template_energy(float(event.xdata))
                return
            if event.button == 3:
                self.remove_template_energy(float(event.xdata))
                return
        if event.xdata is None or event.ydata is None:
            return
        self.xin, self.yin = event.xdata, event.ydata
        if event.dblclick:
            self.energy_clicked = event.xdata
            self.pending_template_row = self._template_row_for_energy(float(event.xdata), self.template_tolerance())
            if getattr(self, "identifications_window", None) is None:
                self.identifications_window = ElementsW(self)
            else:
                self.identifications_window.main = self
                self.identifications_window.refresh()

    def _event_shift_pressed(self, event):
        gui_event = getattr(event, "guiEvent", None)
        try:
            if gui_event is not None and hasattr(gui_event, "modifiers"):
                return bool(gui_event.modifiers() & Qt.ShiftModifier)
        except Exception:
            pass
        key = str(getattr(event, "key", "") or "").lower()
        return "shift" in key
    
    def onrelease(self,event):
        if self._suppress_next_release and event.button == self._suppress_next_release_button:
            self._suppress_next_release = False
            self._suppress_next_release_button = None
            return
        if event.xdata is None or event.ydata is None:
            return
        xout, yout = event.xdata, event.ydata
        if (event.button==1) and (xout > self.xin) and  (yout < self.yin):
            self.ax.axes.set_xlim(self.xin,xout)
            self.ax.axes.set_ylim(yout,self.yin)
            self.canvas.draw()
        elif (event.button==1) and (xout < self.xin) and  (yout > self.yin):
            self.Fxy()
        
    def onmove(self,event):
        if event.xdata is None or event.ydata is None:
            return
        x, y = event.xdata, event.ydata

        oldx=self.X.text().split()
        oldy=self.Y.text().split()
        
        try:
            self.X.setText('X: ' + str(round(x,2)))
        except:
            self.X.setText('X:      -')
        try:
            self.Y.setText('Y: ' + str(round(y,2)))
        except:
            self.Y.setText('Y:      -')

        try:
            odx=float(oldx[1])
            ody=float(oldy[1])
        except:
            odx=0.0
            ody=0.0
        
        if event.button==3:
            xmi,xma = self.ax.axes.get_xlim()
            ymi,yma = self.ax.axes.get_ylim()
            deltax=x-odx
            deltay=y-ody
            dxper=abs(deltax/(xma-xmi))
            dyper=abs(deltay/(yma-ymi))
            self.ax.axes.set_xlim(xmi-deltax,xma-deltax)
            self.ax.axes.set_ylim(ymi-deltay,yma-deltay)
            self.canvas.draw()
            odx=0.
            ody=0.

    def color_picker(self):
        if (len(self.mplspect.selectedIndexes()) !=0):
            color = QColorDialog.getColor(parent=self)
            for ix in self.mplspect.selectedIndexes():
                rw=ix.row()
                linea = self._spectrum_line_for_row(rw)
                if linea is None:
                    continue
                linea.set_color(color.name())
                record = self._spectrum_record_for_row(rw)
                if record is not None:
                    record.color = color.name()
                    self._refresh_list_item_for_record(record)
                else:
                    self.mplspect.item(rw).setForeground(to_qcolor(color.name()))
            self.canvas.draw()
    
    def avg(self):
        yy=[]
        if (len(self.mplspect.selectedIndexes())>1):
            selected_records = []
            for ix in self.mplspect.selectedIndexes():
                rw=ix.row()
                record = self._spectrum_record_for_row(rw)
                linea = None if record is None else record.line_artist
                if linea is None or record is None:
                    continue
                selected_records.append(record)
                if (len(yy)==0):
                    xx=np.asarray(record.x_data, dtype=float)
                    yy=np.asarray(record.y_linear, dtype=float)
                else:
                    y1=np.asarray(record.y_linear, dtype=float)
                    for l in range(len(y1)):
                        yy[l]+=y1[l]
                    
            for ll in range(len(yy)):
                yy[ll]/=len(selected_records)
            record = self._register_spectrum_record(
                "Average spectrum",
                xx,
                yy,
                display_name=f"Average of {len(selected_records)}",
                select=True,
                source_kind="derived",
                metadata={"derived_from": [r.spectrum_id for r in selected_records]},
            )
            if record is not None:
                self._refresh_list_item_for_record(record)
            self.canvas.draw()

    def Rit(self):
        if (self.Rt.isChecked()):
            self.ax.spines['right'].set_visible(True)
        else:
            self.ax.spines['right'].set_visible(False)
        self.canvas.draw()
    
    def Tpp(self):
        if (self.Tp.isChecked()):
            self.ax.spines['top'].set_visible(True)
        else:
            self.ax.spines['top'].set_visible(False)
        self.canvas.draw()

    def About(self):
        HelpW(self).exec_()

    def Options(self):
        OptionsW(self).exec_()

    def Template(self):
        if self.template_window is None:
            self.template_window = TemplateW(self)
        self.template_window.refresh()
        self.template_window.show()
        self.template_window.raise_()
        self.template_window.activateWindow()

    def _template_x_range(self):
        try:
            lo, hi = self.ax.get_xlim()
        except Exception:
            return 0.0
        return abs(float(hi) - float(lo))

    def template_tolerance(self):
        span = self._template_x_range()
        if not np.isfinite(span) or span <= 0:
            return 0.05
        return max(0.02, span * 0.01)

    def _template_sorted_rows(self):
        self.template_rows.sort(key=lambda row: row.energy)

    def _template_refresh_window(self):
        if self.template_window is not None and self.template_window.isVisible():
            self.template_window.refresh()

    def _clear_template_marker_artists(self):
        if not getattr(self, "template_rows", None):
            self.template_marker_lines = []
            return
        for row in self.template_rows:
            marker_line = getattr(row, "marker_line", None)
            if marker_line is not None:
                try:
                    marker_line.remove()
                except Exception:
                    pass
            label_artist = getattr(row, "label_artist", None)
            if label_artist is not None:
                try:
                    label_artist.remove()
                except Exception:
                    pass
            row.marker_line = None
            row.label_artist = None
            row.spectrum_line = None
        self.template_marker_lines = []

    def _draw_template_rows_on_active_spectrum(self, clear_fit_overlay=False):
        record = self._active_spectrum_record()
        if record is None or not getattr(self, "template_rows", None):
            return False
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)
        try:
            with self._suspend_fit_curve_clearing():
                self._clear_template_marker_artists()
                if clear_fit_overlay:
                    self._clear_fit_overlay()
                for row in self.template_rows:
                    y = self._spectrum_y_at_energy_for_line(record.line_artist, row.energy)
                    color = "green" if row.identified else "tab:red"
                    line, = self.ax.plot([row.energy, row.energy], [0.0, y], color=color, linestyle="--", linewidth=1.1)
                    line.set_gid("template_marker")
                    row.marker_line = line
                    row.spectrum_line = record.line_artist
                    self.template_marker_lines.append(line)
                    self._sync_template_row_visual(row)
                self._template_sorted_rows()
                if self.template_window is not None and getattr(self.template_window, "isVisible", lambda: False)():
                    self.template_window.refresh()
                self._template_refresh_window()
                self.canvas.draw_idle()
        finally:
            with self._suspend_fit_curve_clearing():
                self.ax.set_xlim(old_xlim[0], old_xlim[1])
                self.ax.set_ylim(old_ylim[0], old_ylim[1])
            self.ax.set_autoscale_on(prev_autoscale)
            self.canvas.draw_idle()
        return True

    def _active_spectrum_index(self):
        record = self._active_spectrum_record()
        if record is None:
            return None
        return self._record_row_index(record.spectrum_id)

    def _set_active_spectrum_line(self, line):
        record = self._spectrum_record_for_line(line)
        if record is None:
            self.active_spectrum_id = None
            self.active_spectrum_line = None
            self._sync_active_spectrum_arrays(None)
            return
        self._set_active_spectrum_by_id(record.spectrum_id, update_selection=True)

    def rescale_template_markers_to_main_spectrum(self):
        self._draw_template_rows_on_active_spectrum(clear_fit_overlay=False)

    def _on_view_limits_changed(self, axes):
        if getattr(self, "_fit_curve_clear_block", 0) > 0:
            return
        self.clear_fit_curves()
        self._refresh_yellow_identification_labels()

    @contextlib.contextmanager
    def _suspend_fit_curve_clearing(self):
        state = object.__getattribute__(self, "__dict__")
        state["_fit_curve_clear_block"] = int(state.get("_fit_curve_clear_block", 0)) + 1
        try:
            yield
        finally:
            state["_fit_curve_clear_block"] = max(0, int(state.get("_fit_curve_clear_block", 0)) - 1)

    def _spectrum_lines(self):
        return [record.line_artist for record in getattr(self, "spectrum_records", []) if getattr(record, "line_artist", None) is not None]

    def _spectrum_line_for_row(self, row_index):
        records = list(getattr(self, "spectrum_records", []) or [])
        if 0 <= int(row_index) < len(records):
            return records[int(row_index)].line_artist
        return None

    def _template_snapshot_limits(self):
        try:
            return self.ax.get_xlim(), self.ax.get_ylim()
        except Exception:
            return None, None

    def _template_restore_limits(self, xlim, ylim):
        if xlim is None or ylim is None:
            return
        self.ax.set_xlim(xlim[0], xlim[1])
        self.ax.set_ylim(ylim[0], ylim[1])

    def _template_label_offset(self):
        try:
            y0, y1 = self.ax.get_ylim()
            span = abs(float(y1) - float(y0))
        except Exception:
            span = 0.0
        if np is not None and not np.isfinite(span):
            return 0.0
        if span <= 0:
            return 0.0
        return max(span * 0.02, 0.02)

    def _yellow_label_offset(self):
        try:
            y0, y1 = self.ax.get_ylim()
            span = abs(float(y1) - float(y0))
        except Exception:
            span = 0.0
        if np is not None and not np.isfinite(span):
            return 0.0
        if span <= 0:
            return 0.0
        return max(span * 0.03, 0.03)

    def _refresh_yellow_identification_labels(self):
        if not getattr(self, "anno", None):
            return
        offset = self._yellow_label_offset()
        for artist in list(self.anno):
            try:
                x, _ = artist.get_position()
            except Exception:
                continue
            y = float(self.get_main_spectrum_y_at_energy(x)) + offset
            try:
                artist.set_position((x, y))
            except Exception:
                pass

    def _sync_template_row_visual(self, row):
        line = getattr(row, "marker_line", None)
        if line is None:
            return
        y = self._spectrum_y_at_energy_for_line(row.spectrum_line, row.energy)
        color = "green" if getattr(row, "identified", False) else "tab:red"
        try:
            line.set_color(color)
            line.set_xdata([row.energy, row.energy])
            line.set_ydata([0.0, y])
        except Exception:
            pass
        label_artist = getattr(row, "label_artist", None)
        if getattr(row, "identified", False) and row.label_for_plot:
            label_y = y + self._yellow_label_offset()
            if label_artist is None:
                label_artist = self.ax.text(
                    row.energy,
                    label_y,
                    row.label_for_plot,
                    color=color,
                    fontsize=11,
                    ha="center",
                    va="bottom",
                    clip_on=True,
                )
                row.label_artist = label_artist
            else:
                try:
                    label_artist.set_text(row.label_for_plot)
                    label_artist.set_position((row.energy, label_y))
                    label_artist.set_color(color)
                    label_artist.set_visible(True)
                except Exception:
                    pass
        elif label_artist is not None:
            try:
                label_artist.remove()
            except Exception:
                pass
            row.label_artist = None

    def add_template_energy(self, energy):
        if not np.isfinite(energy):
            return
        tol = self.template_tolerance()
        existing = self._template_match_index(energy, tol)
        if existing is not None:
            return
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)
        try:
            with self._suspend_fit_curve_clearing():
                spectrum_line = getattr(self, "active_spectrum_line", None)
                y = self._spectrum_y_at_energy_for_line(spectrum_line, energy)
                line, = self.ax.plot([energy, energy], [0.0, y], color="tab:red", linestyle="--", linewidth=1.1)
                line.set_gid("template_marker")
                self.template_marker_lines.append(line)
                self.template_rows.append(TemplateRow(
                    energy=float(energy),
                    label_for_plot="",
                    label_for_table="",
                    fit_energy="",
                    area="",
                    height="",
                    gaussian_width="",
                    marker_line=line,
                    spectrum_line=spectrum_line,
                ))
                self._clear_fit_overlay()
                self._template_sorted_rows()
        finally:
            with self._suspend_fit_curve_clearing():
                self.ax.set_xlim(old_xlim[0], old_xlim[1])
                self.ax.set_ylim(old_ylim[0], old_ylim[1])
            self.canvas.draw_idle()
        self.ax.set_autoscale_on(prev_autoscale)
        self._template_refresh_window()

    def remove_template_energy(self, energy):
        idx = self._template_match_index(energy, self.template_tolerance())
        if idx is None:
            return
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)
        try:
            with self._suspend_fit_curve_clearing():
                row = self.template_rows.pop(idx)
                if getattr(self, "pending_template_row", None) is row:
                    self.pending_template_row = None
                if row.artist is not None:
                    if row.artist in self.template_marker_lines:
                        self.template_marker_lines.remove(row.artist)
                    row.artist.remove()
                if row.label_artist is not None:
                    try:
                        row.label_artist.remove()
                    except Exception:
                        pass
                self._clear_fit_overlay()
        except Exception:
            pass
        finally:
            with self._suspend_fit_curve_clearing():
                self.ax.set_xlim(old_xlim[0], old_xlim[1])
                self.ax.set_ylim(old_ylim[0], old_ylim[1])
            self.canvas.draw_idle()
            self.ax.set_autoscale_on(prev_autoscale)
            self._template_refresh_window()

    def _remove_template_rows_by_indices(self, indices):
        indices = sorted({int(i) for i in indices}, reverse=True)
        if not indices:
            return
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)
        try:
            with self._suspend_fit_curve_clearing():
                for idx in indices:
                    if idx < 0 or idx >= len(self.template_rows):
                        continue
                    row = self.template_rows.pop(idx)
                    if getattr(self, "pending_template_row", None) is row:
                        self.pending_template_row = None
                    if row.artist is not None:
                        if row.artist in self.template_marker_lines:
                            self.template_marker_lines.remove(row.artist)
                        try:
                            row.artist.remove()
                        except Exception:
                            pass
                    if row.label_artist is not None:
                        try:
                            row.label_artist.remove()
                        except Exception:
                            pass
                self._clear_fit_overlay()
        finally:
            with self._suspend_fit_curve_clearing():
                self.ax.set_xlim(old_xlim[0], old_xlim[1])
                self.ax.set_ylim(old_ylim[0], old_ylim[1])
            self.canvas.draw_idle()
            self.ax.set_autoscale_on(prev_autoscale)
            self._template_refresh_window()

    def remove_template_rows(self, indices):
        self._remove_template_rows_by_indices(indices)

    def clear_template_rows(self):
        if not self.template_rows:
            return
        self.pending_template_row = None
        self._remove_template_rows_by_indices(range(len(self.template_rows)))

    def save_template_csv(self, filename):
        headers = list(getattr(TemplateW, "columns", []))
        if self.template_window is not None and hasattr(self.template_window, "table"):
            table = self.template_window.table
            headers = [table.horizontalHeaderItem(i).text() if table.horizontalHeaderItem(i) is not None else f"Column {i + 1}" for i in range(table.columnCount())]
            row_count = table.rowCount()
            column_count = table.columnCount()
            rows = []
            for r in range(row_count):
                values = []
                for c in range(column_count):
                    item = table.item(r, c)
                    values.append(format_template_value("" if item is None else item.text()))
                rows.append(values)
        else:
            rows = []
            column_count = len(headers)
            for row in self.template_rows:
                values = [
                    format_template_value(row.energy),
                    format_template_value(row.label_for_table),
                    format_template_value(row.fit_energy),
                    format_template_value(row.area),
                    format_template_value(row.height),
                    self._template_row_width_text(row),
                ]
                rows.append(values[:column_count] + [""] * max(0, column_count - len(values)))
        with open(filename, "w", newline="", encoding="utf-8") as fp:
            writer = csv.writer(fp)
            writer.writerow(headers)
            writer.writerows(rows)

    def _csv_row_value(self, row, keys):
        if row is None:
            return ""
        normalized = {normalize_csv_header(k): v for k, v in row.items()}
        for key in keys:
            value = normalized.get(normalize_csv_header(key))
            if value is not None and str(value).strip() != "":
                return value
        return ""

    def _read_template_csv(self, filename):
        rows = []
        with open(filename, "r", newline="", encoding="utf-8") as fp:
            sample = fp.read(2048)
            fp.seek(0)
            has_header = False
            if sample:
                try:
                    has_header = csv.Sniffer().has_header(sample)
                except Exception:
                    has_header = True
            if has_header:
                reader = csv.DictReader(fp)
                for raw in reader:
                    energy = parse_float_text(self._csv_row_value(raw, ["Energy", "Energy (keV)", "energy"]))
                    if energy is None:
                        continue
                    label_table = format_table_label(self._csv_row_value(raw, ["Label", "label", "Label (text)"]))
                    label_plot = table_label_to_plot_label(label_table)
                    rows.append(TemplateRow(
                        energy=float(energy),
                        label_for_plot=label_plot,
                        label_for_table=label_table,
                        fit_energy=str(self._csv_row_value(raw, ["Fit Energy (keV)", "Fit Energy", "fit_energy"])),
                        area=str(self._csv_row_value(raw, ["Area", "Intensity", "intensity"])),
                        height=str(self._csv_row_value(raw, ["Height", "height"])),
                        gaussian_width=str(self._csv_row_value(raw, ["Width", "wg", "Gaussian width", "Gaussian Width", "gaussian_width"]) or ""),
                        identified=bool(label_plot),
                    ))
            else:
                reader = csv.reader(fp)
                for raw in reader:
                    if not raw:
                        continue
                    energy = parse_float_text(raw[0] if len(raw) > 0 else "")
                    if energy is None:
                        continue
                    label_table = format_table_label(raw[1] if len(raw) > 1 else "")
                    label_plot = table_label_to_plot_label(label_table)
                    rows.append(TemplateRow(
                        energy=float(energy),
                        label_for_plot=label_plot,
                        label_for_table=label_table,
                        area="",
                        height="",
                        gaussian_width="",
                        identified=bool(label_plot),
                    ))
        return rows

    def load_template_rows(self, filename):
        try:
            rows = self._read_template_csv(filename)
        except Exception as exc:
            QMessageBox.warning(self, "Load Template", f"Unable to load template:\n{exc}")
            return False
        active_record = self._active_spectrum_record()
        should_draw = active_record is not None
        old_xlim, old_ylim = (None, None)
        prev_autoscale = None
        if should_draw:
            old_xlim, old_ylim = self._template_snapshot_limits()
            prev_autoscale = self.ax.get_autoscale_on()
            self.ax.set_autoscale_on(False)
        try:
            with self._suspend_fit_curve_clearing():
                self.clear_template_rows()
                self.pending_template_row = None
                self.template_rows = []
                for row in rows:
                    self.template_rows.append(row)
            self._template_sorted_rows()
            if should_draw:
                self._draw_template_rows_on_active_spectrum(clear_fit_overlay=True)
            self.canvas.draw_idle()
            self._template_refresh_window()
        finally:
            if should_draw:
                with self._suspend_fit_curve_clearing():
                    self.ax.set_xlim(old_xlim[0], old_xlim[1])
                    self.ax.set_ylim(old_ylim[0], old_ylim[1])
                self.ax.set_autoscale_on(prev_autoscale)
        return True

    def load_template_from_csv_dialog(self):
        if self.template_rows:
            answer = QMessageBox.question(self, "Load Template", "Load Template will replace the current template. Continue?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        default_path = str(BASE_DIR / "template.csv")
        filename, _ = QFileDialog.getOpenFileName(self, "Load Template CSV", default_path, "CSV (*.csv);;All (*.*)")
        if not filename:
            return
        self.load_template_rows(filename)

    def apply_template_to_current_spectrum(self):
        if self._active_spectrum_record() is None:
            QMessageBox.information(self, "Apply Template", "Open a spectrum before applying the template.")
            return False
        if not self.template_rows:
            QMessageBox.information(self, "Apply Template", "The template is empty. Load or add template rows first.")
            return False
        if self._draw_template_rows_on_active_spectrum(clear_fit_overlay=False):
            self.canvas.draw_idle()
            return True
        QMessageBox.information(self, "Apply Template", "Unable to apply the template to the current spectrum.")
        return False

    def _snapshot_spectrum_state(self):
        snapshot = []
        records = list(getattr(self, "spectrum_records", []) or [])
        count = min(self.mplspect.count(), len(records))
        for idx in range(count):
            item = self.mplspect.item(idx)
            color = item.foreground().color() if item is not None else QColor("black")
            record = records[idx]
            snapshot.append((record.spectrum_id, item.text() if item is not None else record.display_name, QColor(color)))
        active_id = getattr(self, "active_spectrum_id", None)
        return snapshot, active_id

    def _restore_spectrum_state(self, snapshot, active_id=None):
        if snapshot is None:
            return
        self.mplspect.clear()
        order = []
        for spectrum_id, text, color in snapshot:
            record = self.spectrum_records_by_id.get(spectrum_id)
            if record is None:
                continue
            record.display_name = text
            order.append(record)
            item = QListWidgetItem(text)
            item.setForeground(color)
            self.mplspect.addItem(item)
        if order:
            self.spectrum_records = order
            self.spectrum_lines = [record.line_artist for record in order if getattr(record, "line_artist", None) is not None]
        if active_id in self.spectrum_records_by_id:
            self._set_active_spectrum_by_id(active_id, update_selection=True)
            self.mplspect.setCurrentRow(self._record_row_index(active_id))
        elif self.spectrum_records:
            self._set_active_spectrum_by_id(self.spectrum_records[0].spectrum_id, update_selection=True)
            self.mplspect.setCurrentRow(0)
        else:
            self._set_active_spectrum_line(None)

    def _current_spectrum_name(self):
        record = self._active_spectrum_record()
        if record is not None and record.display_name:
            return record.display_name
        return "Current spectrum"

    def _quant_rows_from_template(self):
        rows = []
        file_name = self._current_spectrum_name()
        for row in list(getattr(self, "template_rows", []) or []):
            label = getattr(row, "label_for_table", "") or getattr(row, "label_for_plot", "")
            area = parse_float_text(getattr(row, "area", ""))
            if area is None or area <= 0:
                continue
            fit_energy = parse_float_text(getattr(row, "fit_energy", ""))
            energy = fit_energy if fit_energy is not None else parse_float_text(getattr(row, "energy", ""))
            rows.append({
                "file_name": file_name,
                "label": label,
                "line": label,
                "energy": energy,
                "area": float(area),
            })
        return rows

    def _quant_source_rows(self):
        multiple_rows = list(getattr(self, "quant_multiple_fit_rows", []) or [])
        current_rows = self._quant_rows_from_template()
        return multiple_rows if multiple_rows else current_rows

    def _build_quant_fp_table(self, source_rows):
        grouped = {}
        notes = [
            "Method uses fitted peak areas and simplified placeholder FP correction factors; no standards or calibration are applied.",
            "Multiple lines for the same element are summed after correction.",
        ]
        for source in source_rows:
            label = source.get("label", "")
            element, line = parse_fp_label(label)
            if not element:
                notes.append(f"Skipped label without element/line: {label}")
                continue
            area = parse_float_text(source.get("area", ""))
            if area is None or area <= 0:
                continue
            energy = parse_float_text(source.get("energy", ""))
            if energy is None:
                energy = 0.0
                notes.append(f"Neutral energy factor used for {element} {line}")
            factor = fp_sensitivity_factor(line, energy)
            if factor <= 0:
                factor = 1.0
                notes.append(f"Neutral sensitivity factor used for {element} {line}")
            corrected = float(area) / factor
            key = (source.get("file_name", "Current spectrum"), element)
            entry = grouped.setdefault(key, {
                "file_name": key[0],
                "element": element,
                "lines": [],
                "area": 0.0,
                "corrected_intensity": 0.0,
            })
            if line and line not in entry["lines"]:
                entry["lines"].append(line)
            entry["area"] += float(area)
            entry["corrected_intensity"] += corrected

        totals = {}
        for entry in grouped.values():
            totals[entry["file_name"]] = totals.get(entry["file_name"], 0.0) + entry["corrected_intensity"]

        rows = []
        for (_file_name, element), entry in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1])):
            corrected = entry["corrected_intensity"]
            area = entry["area"]
            total = totals.get(entry["file_name"], 0.0)
            rows.append({
                "file_name": entry["file_name"],
                "element": element,
                "line": "+".join(entry["lines"]) if entry["lines"] else "",
                "area": area,
                "correction_factor": area / corrected if corrected > 0 else 1.0,
                "corrected_intensity": corrected,
                "relative_percent": 100.0 * corrected / total if total > 0 else 0.0,
            })
        return rows, notes

    def QuantFP(self):
        source_rows = self._quant_source_rows()
        if not source_rows:
            QMessageBox.information(
                self,
                "Quantitative FP",
                "No fitted template areas are available. Run Fit Curve or Multiple Fit first.",
            )
            return
        rows, notes = self._build_quant_fp_table(source_rows)
        if not rows:
            QMessageBox.information(
                self,
                "Quantitative FP",
                "No identified fitted peaks were available for quantitative FP analysis.",
            )
            return
        self.quant_window = QuantFPW(rows, notes, self)
        self.quant_window.show()

    def QuantFPStep1(self):
        xrl, import_error = load_xraylib()
        if xrl is None:
            QMessageBox.warning(
                self,
                "Quantitative FP Step 1",
                "xraylib is required for Quantitative FP Step 1.\n\n"
                "Install it with:\npython3 -m pip install xraylib\n\n"
                f"Import error: {import_error}",
            )
            return
        source_rows = self._quant_source_rows()
        if not source_rows:
            QMessageBox.information(
                self,
                "Quantitative FP Step 1",
                "No fitted template areas are available. Run Fit Curve or Multiple Fit first.",
            )
            return
        summary_rows, detail_rows, notes = compute_quant_fp_step1(source_rows, xrl, self.options)
        if not summary_rows:
            QMessageBox.information(
                self,
                "Quantitative FP Step 1",
                "No identified fitted peaks were available for Quantitative FP Step 1.",
            )
            return
        self.quant_step1_window = QuantFPStep1W(summary_rows, detail_rows, notes, self)
        self.quant_step1_window.show()

    def refresh_file_list_colors(self):
        lines = self._spectrum_lines()
        count = min(self.mplspect.count(), len(lines))
        for idx in range(count):
            item = self.mplspect.item(idx)
            if item is None:
                continue
            if idx == 0:
                item.setForeground(QColor(Qt.black))
            else:
                item.setForeground(to_qcolor(lines[idx].get_color()))
        try:
            self.mplspect.viewport().update()
        except Exception:
            pass

    def _set_main_spectrum_by_index(self, index, refresh_template=True):
        records = list(getattr(self, "spectrum_records", []) or [])
        if index < 0 or index >= len(records):
            return False
        if index == 0:
            if refresh_template:
                self.clear_fit_curves()
                self.rescale_template_markers_to_main_spectrum()
            return True
        first_record = records[0]
        selected_record = records[index]
        first_line = first_record.line_artist
        selected_line = selected_record.line_artist
        first_color = first_line.get_color() if first_line is not None else "black"
        selected_color = selected_line.get_color() if selected_line is not None else "black"
        first_item = self.mplspect.takeItem(0)
        selected_item = self.mplspect.takeItem(index - 1)
        if selected_item is not None:
            self.mplspect.insertItem(0, selected_item)
        if first_item is not None:
            self.mplspect.insertItem(index, first_item)
        records[0], records[index] = records[index], records[0]
        try:
            if first_line is not None:
                first_line.set_color(selected_color)
        except Exception:
            pass
        try:
            if selected_line is not None:
                selected_line.set_color(first_color)
        except Exception:
            pass
        self.spectrum_records = records
        self.spectrum_lines = [record.line_artist for record in records if getattr(record, "line_artist", None) is not None]
        self.spectrum_records_by_id = {record.spectrum_id: record for record in records}
        self.spectrum_id_by_line = {record.line_artist: record.spectrum_id for record in records if getattr(record, "line_artist", None) is not None}
        self.refresh_file_list_colors()
        self._set_active_spectrum_by_id(records[0].spectrum_id, update_selection=True)
        self.mplspect.setCurrentRow(0)
        if refresh_template:
            self.clear_fit_curves()
            self.rescale_template_markers_to_main_spectrum()
        return True

    def set_to_main(self):
        selected = self.mplspect.selectedIndexes()
        if not selected:
            return
        idx = min(ix.row() for ix in selected)
        if idx <= 0:
            QMessageBox.information(self, "Set to main", "The first spectrum is already the main spectrum.")
            return
        if self._set_main_spectrum_by_index(idx, refresh_template=True):
            self.canvas.draw_idle()

    def _excel_unique_sheet_name(self, base_name, used_names):
        name = format_template_value(base_name) or "Sheet"
        name = re.sub(r"[\[\]\:\*\?\/\\]", "_", name).strip()
        name = re.sub(r"\s+", " ", name)
        if not name:
            name = "Sheet"
        name = name[:31]
        candidate = name
        counter = 2
        while candidate in used_names or not candidate:
            suffix = f"_{counter}"
            candidate = f"{name[:31 - len(suffix)]}{suffix}"[:31]
            counter += 1
        used_names.add(candidate)
        return candidate

    def MultipleFit(self):
        if np is None:
            QMessageBox.warning(self, "Multiple Fit", "numpy is not available.")
            return
        try:
            from openpyxl import Workbook
        except Exception:
            QMessageBox.warning(self, "Multiple Fit", "openpyxl is not available.")
            return
        if self._active_spectrum_record() is None or not self._spectrum_lines():
            QMessageBox.information(self, "Multiple Fit", "Open one or more spectra before running Multiple Fit.")
            return
        if not self.template_rows:
            QMessageBox.information(self, "Multiple Fit", "No template lines are available.")
            return
        default_path = str(BASE_DIR / "multiple_fit.xlsx")
        filename, _ = QFileDialog.getSaveFileName(self, "Save Multiple Fit Excel", default_path, "Excel (*.xlsx)")
        if not filename:
            return
        if not filename.lower().endswith(".xlsx"):
            filename += ".xlsx"
        rows_reference = list(self._template_visible_fit_rows())
        if not rows_reference:
            QMessageBox.information(self, "Multiple Fit", "No visible template lines were found.")
            return
        snapshot, original_active = self._snapshot_spectrum_state()
        self.quant_multiple_fit_rows = []
        workbook = Workbook()
        workbook.remove(workbook.active)
        used_names = set()
        row_sheets = {}
        for row in rows_reference:
            base_name = format_template_value(getattr(row, "label_for_table", ""))
            if not base_name:
                base_name = format_template_value(row.energy)
            sheet = workbook.create_sheet(title=self._excel_unique_sheet_name(base_name, used_names))
            sheet.append(["File name", "Height", "Width", "Area"])
            row_sheets[id(row)] = sheet
        batch_log = []
        for spectrum_id, file_name, _color in snapshot:
            current_index = self._record_row_index(spectrum_id)
            if current_index < 0:
                batch_log.append((file_name, "Spectrum id not found"))
                for row in rows_reference:
                    row_sheets[id(row)].append([file_name, "", "", ""])
                continue
            self._set_main_spectrum_by_index(current_index, refresh_template=True)
            fit_rows = list(self._template_visible_fit_rows())
            if not fit_rows:
                batch_log.append((file_name, "No visible template lines were found"))
                for row in rows_reference:
                    row_sheets[id(row)].append([file_name, "", "", ""])
                continue
            ok = self._fit_single_rows(fit_rows, show_dialogs=False)
            if not ok:
                batch_log.append((file_name, getattr(self, "_last_fit_curve_error", "Fit failed")))
                for row in rows_reference:
                    row_sheets[id(row)].append([file_name, "", "", ""])
                self.clear_fit_curves()
                continue
            result_map = {id(row): result for row, result in zip(fit_rows, getattr(self, "fit_results", []))}
            for row in rows_reference:
                result = result_map.get(id(row))
                if result is None:
                    row_sheets[id(row)].append([file_name, "", "", ""])
                    continue
                height = result.get("height", "")
                width = result.get("width", "")
                area = result.get("area", "")
                self.quant_multiple_fit_rows.append({
                    "file_name": file_name,
                    "label": getattr(row, "label_for_table", "") or result.get("label_for_table", ""),
                    "energy": result.get("fit_energy", result.get("energy", getattr(row, "energy", ""))),
                    "area": area,
                })
                row_sheets[id(row)].append([
                    file_name,
                    round(float(height), 3) if height != "" else "",
                    round(float(width), 3) if width != "" else "",
                    round(float(area), 3) if area != "" else "",
                ])
            self.clear_fit_curves()
        if batch_log:
            log_sheet = workbook.create_sheet(title=self._excel_unique_sheet_name("Log", used_names))
            log_sheet.append(["File name", "Message"])
            for file_name, message in batch_log:
                log_sheet.append([file_name, message])
        try:
            workbook.save(filename)
        except Exception as exc:
            self._restore_spectrum_state(snapshot, original_active)
            QMessageBox.warning(self, "Multiple Fit", f"Unable to save Excel file:\n{exc}")
            return
        self._restore_spectrum_state(snapshot, original_active)
        self.rescale_template_markers_to_main_spectrum()
        self.clear_fit_curves()
        self.canvas.draw_idle()
        QMessageBox.information(self, "Multiple Fit", f"Multiple Fit saved to:\n{filename}")

    def _fit_gaussian_model(self, rows, fix_line_energy=False, fix_gaussian_width=False, fixed_width=0.1):
        def _model(x, *params):
            x = np.asarray(x, dtype=float)
            idx = 0
            slope = float(params[idx]); idx += 1
            intercept = float(params[idx]); idx += 1
            y = slope * x + intercept
            for row in rows:
                amp = float(params[idx]); idx += 1
                if fix_line_energy:
                    center = float(row.energy)
                else:
                    center = float(params[idx]); idx += 1
                if fix_gaussian_width:
                    width = float(fixed_width)
                else:
                    width = float(params[idx]); idx += 1
                width = max(abs(width), 1e-12)
                y += amp * np.exp(-0.5 * ((x - center) / width) ** 2)
            return y

        return _model

    def _fit_single_rows(self, rows, show_dialogs=True):
        self._last_fit_curve_error = ""
        logger = logging.getLogger(__name__)

        def fail(message, kind="information"):
            self._last_fit_curve_error = message
            if show_dialogs:
                if kind == "warning":
                    QMessageBox.warning(self, "Fit Curve", message)
                else:
                    QMessageBox.information(self, "Fit Curve", message)
            return False

        def emit_diagnostic(message):
            self._last_fit_curve_error = message
            print(message)
            logger.warning(message)
            try:
                self.statusBar().showMessage(message.replace("\n", " | "), 10000)
            except Exception:
                pass

        def format_number(value):
            try:
                if np.isfinite(value):
                    return f"{float(value):.12g}"
            except Exception:
                pass
            return str(value)

        def build_x0_infeasible_report(param_specs):
            offenders = []
            for name, value, lower, upper in param_specs:
                value_f = float(value)
                lower_f = float(lower)
                upper_f = float(upper)
                if lower_f > upper_f or not np.isfinite(value_f) or value_f < lower_f or value_f > upper_f:
                    offenders.append((name, value_f, lower_f, upper_f))
            if not offenders:
                return ""
            lines = ["x0 infeasible:"]
            for name, value, lower, upper in offenders:
                lines.append(f"parameter = {name}")
                lines.append(f"value = {format_number(value)}")
                lines.append(f"lower bound = {format_number(lower)}")
                lines.append(f"upper bound = {format_number(upper)}")
                lines.append("")
            return "\n".join(lines).rstrip()

        if np is None:
            return fail("numpy is not available.", "warning")
        try:
            from scipy.optimize import curve_fit
        except Exception:
            return fail("scipy.optimize is not available.", "warning")
        active_record = self._active_spectrum_record()
        if active_record is None:
            return fail("Open a spectrum before running Fit Curve.")
        logger.info("Starting fit: spectrum_id=%s file=%s", active_record.spectrum_id, active_record.file_path)
        if not rows:
            return fail("No visible template lines were found.")
        xd, yd = self._active_spectrum_arrays()
        if xd is None or yd is None:
            return fail("The active spectrum is invalid or unavailable.", "warning")
        try:
            lo, hi = self.ax.get_xlim()
        except Exception:
            lo, hi = float(np.min(xd)), float(np.max(xd))
        lo, hi = sorted((float(lo), float(hi)))
        mask = (xd >= lo) & (xd <= hi)
        xs = np.asarray(xd[mask], dtype=float)
        ys = np.asarray(yd[mask], dtype=float)
        if xs.size < 8:
            return fail("Too few points in the visible window.")
        fixed_width = self._safe_fixed_gaussian_width()
        if not np.isfinite(fixed_width) or fixed_width <= 0:
            fixed_width = 0.1
        fix_line_energy = bool(self.options.fix_line_energy)
        fix_gaussian_width = bool(self.options.fix_gaussian_width)
        x_span = max(float(xs.max() - xs.min()), 1e-9)
        dx = float(np.median(np.diff(np.sort(xs)))) if xs.size > 2 else x_span / max(xs.size - 1, 1)
        width0_default = max(fixed_width, abs(dx), x_span * 0.01)
        half_window = max(5.0 * fixed_width, x_span * 0.08, abs(dx) * 4.0)
        if xs.size >= 2:
            try:
                slope0, intercept0 = np.polyfit(xs, ys, 1)
            except Exception:
                slope0 = 0.0
                intercept0 = float(np.median(ys))
        else:
            slope0 = 0.0
            intercept0 = float(np.median(ys))
        if not np.isfinite(slope0):
            slope0 = 0.0
        if not np.isfinite(intercept0):
            intercept0 = float(np.median(ys))
        p0 = [float(slope0), float(intercept0)]
        bounds_lo = [-np.inf, -np.inf]
        bounds_hi = [np.inf, np.inf]
        param_specs = [
            ("slope", float(slope0), -np.inf, np.inf),
            ("intercept", float(intercept0), -np.inf, np.inf),
        ]
        for row in rows:
            row_name = getattr(row, "label_for_table", "") or getattr(row, "label_for_plot", "") or format_template_value(row.energy)
            peak_y = float(self._spectrum_y_at_energy_for_line(self.active_spectrum_line, row.energy))
            baseline_at_center = float(slope0 * row.energy + intercept0)
            amp0 = max(peak_y - baseline_at_center, 1e-9)
            p0.append(amp0)
            bounds_lo.append(0.0)
            bounds_hi.append(np.inf)
            param_specs.append((f"amplitude ({row_name})", float(amp0), 0.0, np.inf))
            if not fix_line_energy:
                center0 = float(row.energy)
                p0.append(center0)
                lower_bound = max(float(xs.min()), center0 - half_window)
                upper_bound = min(float(xs.max()), center0 + half_window)
                bounds_lo.append(lower_bound)
                bounds_hi.append(upper_bound)
                param_specs.append((f"center ({row_name})", center0, lower_bound, upper_bound))
            if not fix_gaussian_width:
                width0 = row.width_value(width0_default)
                if width0 is None or not np.isfinite(width0) or width0 <= 0:
                    width0 = width0_default
                p0.append(float(width0))
                lower_bound = max(abs(dx) * 0.1, 1e-9)
                upper_bound = max(x_span, fixed_width * 20.0, width0_default * 20.0)
                bounds_lo.append(lower_bound)
                bounds_hi.append(upper_bound)
                param_specs.append((f"sigma ({row_name})", float(width0), lower_bound, upper_bound))
        x0_infeasible_report = build_x0_infeasible_report(param_specs)
        if x0_infeasible_report:
            emit_diagnostic(x0_infeasible_report)
        model = self._fit_gaussian_model(rows, fix_line_energy=fix_line_energy, fix_gaussian_width=fix_gaussian_width, fixed_width=fixed_width)
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)
        try:
            with self._suspend_fit_curve_clearing():
                popt, _ = curve_fit(
                    model,
                    xs,
                    ys,
                    p0=np.asarray(p0, dtype=float),
                    bounds=(np.asarray(bounds_lo, dtype=float), np.asarray(bounds_hi, dtype=float)),
                    maxfev=max(4000, int(getattr(self.options, "iterations", 50)) * 400),
                )
        except Exception as exc:
            self.ax.set_autoscale_on(prev_autoscale)
            with self._suspend_fit_curve_clearing():
                self._template_restore_limits(old_xlim, old_ylim)
            if "x0 is infeasible" in str(exc) and x0_infeasible_report:
                return fail(f"Fit failed:\n{exc}\n\n{x0_infeasible_report}", "warning")
            return fail(f"Fit failed:\n{exc}", "warning")
        self._clear_fit_overlay()
        fit_x = np.asarray(xs, dtype=float)
        fit_y = model(fit_x, *popt)
        slope = float(popt[0])
        intercept = float(popt[1])
        background = slope * fit_x + intercept
        self.fit_results = []
        self.fit_overlay_lines = []
        bg_line, = self.ax.plot(fit_x, self._fit_display_y_for_linear(background), linestyle=":", color="0.35", linewidth=1.1)
        bg_line.set_gid("fit_background")
        bg_line.fit_y_linear = np.asarray(background, dtype=float)
        total_line, = self.ax.plot(fit_x, self._fit_display_y_for_linear(fit_y), color="magenta", linewidth=1.4)
        total_line.set_gid("fit_total")
        total_line.fit_y_linear = np.asarray(fit_y, dtype=float)
        self.fit_overlay_lines.extend([bg_line, total_line])
        idx = 2
        for row in rows:
            amp = float(popt[idx]); idx += 1
            if fix_line_energy:
                center = float(row.energy)
            else:
                center = float(popt[idx]); idx += 1
            if fix_gaussian_width:
                width = float(fixed_width)
            else:
                width = float(popt[idx]); idx += 1
            width = max(abs(width), 1e-12)
            component = amp * np.exp(-0.5 * ((fit_x - center) / width) ** 2)
            comp_line, = self.ax.plot(fit_x, self._fit_display_y_for_linear(component), linestyle="--", linewidth=0.9, alpha=0.7)
            comp_line.set_gid("fit_component")
            comp_line.fit_y_linear = np.asarray(component, dtype=float)
            self.fit_overlay_lines.append(comp_line)
            area = float(abs(amp) * width * math.sqrt(2.0 * math.pi))
            height = float(abs(amp))
            row.fit_energy = format_template_value(center)
            row.area = format_template_value(area)
            row.height = format_template_value(height)
            row.width = format_template_value(width)
            self.fit_results.append({
                "energy": float(row.energy),
                "fit_energy": float(center),
                "area": float(area),
                "height": float(height),
                "width": float(width),
                "label_for_plot": getattr(row, "label_for_plot", ""),
                "label_for_table": getattr(row, "label_for_table", ""),
                "identified": bool(getattr(row, "identified", False)),
            })
        if self.template_window is not None:
            self.template_window.refresh()
        with self._suspend_fit_curve_clearing():
            self._template_restore_limits(old_xlim, old_ylim)
        self.ax.set_autoscale_on(prev_autoscale)
        self.canvas.draw_idle()
        self._arm_fit_curve_timer()
        self.statusBar().showMessage(f"Fit Curve: {len(rows)} visible template line(s) fitted", 3000)
        return True

    def FitSingle(self):
        rows = self._template_visible_fit_rows()
        self._fit_single_rows(rows)

    def Assign(self):
        idents = list(getattr(self, "current_identifications", []) or [])
        if not idents:
            ident = getattr(self, "current_identification", None)
            if ident:
                idents = [ident]
        if not idents:
            QMessageBox.information(self, "Assign", "No identification is currently selected.")
            return
        if not self.template_rows:
            QMessageBox.information(self, "Assign", "No template lines are available.")
            return
        threshold = 2.0 * self._safe_fixed_gaussian_width()
        if np is not None and not np.isfinite(threshold):
            threshold = 0.2
        if threshold <= 0:
            threshold = 0.2
        old_xlim, old_ylim = self._template_snapshot_limits()
        prev_autoscale = self.ax.get_autoscale_on()
        self.ax.set_autoscale_on(False)
        assignments = {}
        try:
            with self._suspend_fit_curve_clearing():
                for ident in idents:
                    label_for_plot = format_plot_label(ident.get("label_for_plot", ident.get("label", "")))
                    label_for_table = format_table_label(ident.get("label_for_table", label_for_plot))
                    energy = ident.get("energy", None)
                    if not label_for_plot:
                        continue
                    try:
                        energy = float(energy)
                    except (TypeError, ValueError):
                        continue
                    idx = self._template_match_index(energy, threshold)
                    if idx is None:
                        continue
                    distance = abs(self.template_rows[idx].energy - energy)
                    if distance >= threshold:
                        continue
                    current = assignments.get(idx)
                    if current is None or distance < current[0]:
                        assignments[idx] = (distance, label_for_plot, label_for_table, energy)
                if not assignments:
                    QMessageBox.information(self, "Assign", "No template line is close enough to the selected identifications.")
                    return
                for idx, (_, label_for_plot, label_for_table, _) in assignments.items():
                    row = self.template_rows[idx]
                    self.assign_label_to_template_row(row, label_for_plot, label_for_table)
                self._template_sorted_rows()
                if self.template_window is not None:
                    self.template_window.refresh()
                self._template_refresh_window()
                self.canvas.draw_idle()
                self.statusBar().showMessage(f"Assigned {len(assignments)} identification(s) to template lines", 2000)
        finally:
            with self._suspend_fit_curve_clearing():
                self.ax.set_xlim(old_xlim[0], old_xlim[1])
                self.ax.set_ylim(old_ylim[0], old_ylim[1])
            self.ax.set_autoscale_on(prev_autoscale)

    def _template_match_index(self, energy, tolerance=None):
        if not self.template_rows:
            return None
        tolerance = self.template_tolerance() if tolerance is None else float(tolerance)
        idx = min(range(len(self.template_rows)), key=lambda i: abs(self.template_rows[i].energy - energy))
        if abs(self.template_rows[idx].energy - energy) <= tolerance:
            return idx
        return None

    def _template_row_for_energy(self, energy, tolerance=None):
        idx = self._template_match_index(energy, tolerance)
        if idx is None:
            return None
        return self.template_rows[idx]

    def assign_label_to_template_row(self, row, label_for_plot, label_for_table=None):
        if row is None:
            return False
        label_for_plot = format_plot_label(label_for_plot)
        label_for_table = format_table_label(label_for_table if label_for_table is not None else label_for_plot)
        row.label_for_plot = label_for_plot
        row.label_for_table = label_for_table
        row.identified = bool(label_for_plot)
        self._sync_template_row_visual(row)
        return True

    def _safe_fixed_gaussian_width(self):
        value = parse_float_text(getattr(self, "fixed_gaussian_width", None))
        if value is None or (np is not None and not np.isfinite(value)) or value <= 0:
            return 0.1
        return float(value)

    def _default_width_text(self):
        return format_template_value(self._safe_fixed_gaussian_width())

    def _template_row_width_text(self, row):
        if row is None:
            return ""
        value = getattr(row, "gaussian_width", "")
        if str(value).strip():
            return format_template_value(value)
        return ""

    def _template_row_fit_energy_value(self, row):
        if row is None:
            return None
        value = parse_float_text(getattr(row, "fit_energy", ""))
        if value is not None:
            return float(value)
        return float(getattr(row, "energy", 0.0))

    def _template_visible_fit_rows(self):
        line = getattr(self, "active_spectrum_line", None)
        if line is None:
            return []
        try:
            lo, hi = self.ax.get_xlim()
        except Exception:
            return []
        lo, hi = sorted((float(lo), float(hi)))
        rows = []
        for row in self.template_rows:
            if getattr(row, "spectrum_line", None) not in (None, line):
                continue
            if not np.isfinite(getattr(row, "energy", np.nan)):
                continue
            if lo <= float(row.energy) <= hi:
                rows.append(row)
        return rows

    def _clear_fit_overlay(self):
        if not getattr(self, "fit_overlay_lines", None):
            self.fit_overlay_lines = []
            timer = getattr(self, "fit_curve_timer", None)
            if timer is not None:
                try:
                    timer.stop()
                except Exception:
                    pass
            return
        for line in list(self.fit_overlay_lines):
            try:
                line.remove()
            except Exception:
                pass
        self.fit_overlay_lines = []
        timer = getattr(self, "fit_curve_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except Exception:
                pass
        self.canvas.draw_idle()

    def clear_fit_curves(self):
        self._clear_fit_overlay()

    def clear_fit_overlay(self):
        self._clear_fit_overlay()

    def _arm_fit_curve_timer(self):
        timer = getattr(self, "fit_curve_timer", None)
        if timer is None:
            return
        try:
            timer.stop()
            timer.start(5000)
        except Exception:
            pass

    def update_template_markers_after_transform(self, affected_lines=None, x_shift=0.0, x_scale=1.0, y_scale=1.0):
        affected = set(affected_lines or [])
        if not affected:
            return
        old_xlim, old_ylim = self._template_snapshot_limits()
        with self._suspend_fit_curve_clearing():
            for row in self.template_rows:
                if row.spectrum_line not in affected:
                    continue
                if not np.isfinite(row.energy):
                    continue
                new_energy = float(row.energy) * float(x_scale) + float(x_shift)
                row.energy = new_energy
                self._sync_template_row_visual(row)
                if row.spectrum_line is getattr(self, "active_spectrum_line", None):
                    try:
                        self.active_spectrum_x = np.asarray(row.spectrum_line.get_xdata(), dtype=float)
                        self.active_spectrum_y = np.asarray(row.spectrum_line.get_ydata(), dtype=float)
                    except Exception:
                        pass
            self._template_sorted_rows()
            self._template_restore_limits(old_xlim, old_ylim)
            self.canvas.draw_idle()
            self._template_refresh_window()

    def _spectrum_y_at_energy_for_line(self, spectrum_line, energy):
        record = self._spectrum_record_for_line(spectrum_line)
        if record is not None:
            xs = np.asarray(record.x_data, dtype=float)
            ys = np.asarray(record.y_display, dtype=float)
        elif spectrum_line is not None and hasattr(spectrum_line, "get_xdata") and hasattr(spectrum_line, "get_ydata"):
            xs = np.asarray(spectrum_line.get_xdata(), dtype=float)
            ys = np.asarray(spectrum_line.get_ydata(), dtype=float)
        else:
            return 0.0
        if xs.size == 0 or ys.size == 0:
            return 0.0
        n = min(xs.size, ys.size)
        if n <= 0:
            return 0.0
        xs = xs[:n]
        ys = ys[:n]
        order = np.argsort(xs)
        xs = xs[order]
        ys = ys[order]
        return float(np.interp(float(energy), xs, ys, left=ys[0], right=ys[-1]))

    def _main_spectrum_line(self):
        record = self._active_spectrum_record()
        if record is not None and record.line_artist is not None:
            return record.line_artist
        spectrum_lines = self._spectrum_lines()
        return spectrum_lines[0] if spectrum_lines else None

    def get_main_spectrum_y_at_energy(self, energy):
        return self._spectrum_y_at_energy_for_line(self._main_spectrum_line(), energy)

    def _active_spectrum_arrays(self):
        record = self._active_spectrum_record()
        if record is None:
            return None, None
        xd = np.asarray(record.x_data, dtype=float)
        yd = np.asarray(record.y_linear, dtype=float)
        if xd.size == 0 or yd.size == 0:
            return None, None
        n = min(xd.size, yd.size)
        if n <= 2:
            return None, None
        xd = xd[:n]
        yd = yd[:n]
        order = np.argsort(xd)
        xd = xd[order]
        yd = yd[order]
        return xd, yd

    def _spectrum_y_at_energy(self, energy):
        xd, yd = self._active_spectrum_arrays()
        if xd is None or yd is None:
            return 0.0
        return float(np.interp(float(energy), xd, yd, left=yd[0], right=yd[-1]))
            
    
    def opnfile(self):
        options = QFileDialog.Options()
        options |= QFileDialog.DontUseNativeDialog
        start_dir = self._spectrum_dialog_start_dir()
        fileName, _ = QFileDialog.getOpenFileNames(self, "Choose Spectrum File", start_dir, "Spectra (*.txt *.dat *.spt *.*)", options=options)
        if not fileName:
            return
        loaded_any = False
        
        for fn in fileName:
            fil, fil_ext = os.path.splitext(fn)
            
            if fil_ext == ".spt":
                x, f = read_spt_spectrum(fn, float(self.shed.text()))
                        
            elif fil_ext.upper() == ".MCA": 
                with open(fn) as fp: 
                    x=[]
                    f=[]
                    for i in range(13):
                        line = fp.readline()
                    
                    line = fp.readline()
                    d=line.split()
                    x0=float(d[0])
                    y0=float(d[1])
                    line = fp.readline()
                    d=line.split()
                    x1=float(d[0])
                    y1=float(d[1])
                    
                    b=(y1-y0)/(x1-x0)
                    a=y1-(b*x1) 
                    line = fp.readline()
                    j=-1
                    while True:
                        j+=1
                        line = fp.readline()
                        if (line !='<<END>>\n'):
                            x.append(a+b*j+float(self.shed.text()))
                            f.append(float(line))
                        else:
                            break
                
            else:
                with open(fn) as fp: 
                    x=[]
                    f=[]
                    for l in fp:
                        line = fp.readline()
                        try:
                            xx,yy=line.split()
                            x.append(float(xx)+float(self.shed.text()))
                            f.append(float(yy))
                        except:
                            pass

            display_name = self._unique_display_name(fn)
            record = self._register_spectrum_record(
                fn,
                x,
                f,
                display_name=display_name,
                select=not loaded_any and len(self.spectrum_records) == 0,
                source_kind="file",
                metadata={"file_name": os.path.basename(fn), "file_path": fn},
            )
            if record is not None:
                self._refresh_list_item_for_record(record)
                self._refresh_spectrum_record_display(record, scale=self._current_scale())
            self.ax.autoscale(True)
            self.canvas.draw()
            self._set_last_spectrum_directory(os.path.dirname(os.path.abspath(fn)))
            loaded_any = True
        if loaded_any:
            try:
                save_app_preferences(self.options, self.view_preferences)
            except Exception:
                pass
        if self.spectrum_records:
            self._set_active_spectrum_by_id(self.spectrum_records[0].spectrum_id, update_selection=True)
                    
    def Batch(self):
        BatchW(self).show()
        
    def Sav(self):
        pass
        
    def autos(self):
        spectrum_lines = self._spectrum_lines()
        if len(spectrum_lines) == 0:
            return
        new_bot=np.inf
        new_top=-np.inf
        margin=0.05
        lo,hi = self.ax.get_xlim()
        for linea in spectrum_lines:
            xd = linea.get_xdata()
            yd = linea.get_ydata()
            if len(xd) == 0 or len(yd) == 0:
                continue
            y_displayed = yd[((xd>lo) & (xd<hi))]
            if len(y_displayed) == 0:
                continue
            h = np.max(y_displayed) - np.min(y_displayed)
            miny = np.min(y_displayed)-margin*h
            maxy = np.max(y_displayed)+margin*h
            if (miny < new_bot): 
                new_bot=miny
            if (maxy > new_top):
                new_top = maxy

        if np.isfinite(new_bot) and np.isfinite(new_top):
            self.ax.set_ylim(new_bot, new_top)
        
    def voff(self):
        for ix in self.mplspect.selectedIndexes():
            rw=ix.row()
            linea = self._spectrum_line_for_row(rw)
            if linea is None:
                continue
            record = self._spectrum_record_for_row(rw)
            if linea.get_visible() == True:
                linea.set_visible(False)
                if record is not None:
                    record.visible = False
                    self._refresh_list_item_for_record(record)
                else:
                    self.mplspect.item(rw).setForeground(QColor(Qt.gray))
            else:
                linea.set_visible(True)
                colo=linea.get_color()
                if record is not None:
                    record.visible = True
                    record.color = colo
                    self._refresh_list_item_for_record(record)
                else:
                    self.mplspect.item(rw).setForeground(to_qcolor(colo))
                
        self.canvas.draw()
        
    def dels(self):
        rw=[]
        w=self.mplspect.selectedIndexes()
        for ix in w:
            rw.append(int(ix.row()))
        rw.sort(reverse=True)
        removed_active = False
        for h in rw:
            linea = self._spectrum_line_for_row(h)
            record = self._spectrum_record_for_row(h)
            if linea is not None:
                try:
                    linea.remove()
                except Exception:
                    pass
                if record is not None:
                    removed_active = removed_active or (record.spectrum_id == self.active_spectrum_id)
                    self.spectrum_records_by_id.pop(record.spectrum_id, None)
                    self.spectrum_id_by_line.pop(linea, None)
                    try:
                        self.spectrum_records.remove(record)
                    except ValueError:
                        pass
                if 0 <= h < len(self.spectrum_lines):
                    self.spectrum_lines.pop(h)
            if (len(self._spectrum_lines()) != 0): 
                self.autos()
            else:
                self.ax.clear()
                self._apply_axes_style()
                self.changegrid()
            for item in self.mplspect.selectedItems():
                self.mplspect.takeItem(self.mplspect.row(item))
        if removed_active:
            first_record = self.spectrum_records[0] if self.spectrum_records else None
            self._set_active_spectrum_by_id(first_record.spectrum_id, update_selection=True) if first_record is not None else self._set_active_spectrum_line(None)
        elif self._active_spectrum_record() is not None:
            self._set_active_spectrum_by_id(self._active_spectrum_record().spectrum_id, update_selection=True)
        self.canvas.draw()
            
    def Fx(self):
        self.ax.autoscale(enable=True, axis='x', tight=True)
        self.canvas.draw()
        
    def Fy(self): 
        self.autos()
        self.canvas.draw()
        
    def Fxy(self):
        self.ax.autoscale(enable=True, axis='x', tight=True)
        self.autos()
        self.canvas.draw()
        
    def piu(self):
        if (len(self.mplspect.selectedIndexes()) != 0):
            affected = []
            for ix in self.mplspect.selectedIndexes():
                rw=ix.row()
                linea = self._spectrum_line_for_row(rw)
                if linea is None:
                    continue
                record = self._spectrum_record_for_row(rw)
                xx=linea.get_xdata()
                linea.set_xdata(xx+float(self.shs.text()))
                if record is not None:
                    record.x_data = np.asarray(xx, dtype=float) + float(self.shs.text())
                affected.append(linea)
            valsh=self.shed.text()
            fvalsh=round(float(valsh)+float(self.shs.text()),4)
            self.shed.setText(str(fvalsh))
            self.update_template_markers_after_transform(affected_lines=affected, x_shift=float(self.shs.text()))
            self.canvas.draw()
        
    def goup(self):
        if (len(self.mplspect.selectedIndexes()) != 0):
            affected = []
            for ix in self.mplspect.selectedIndexes():
                rw=ix.row()
                linea = self._spectrum_line_for_row(rw)
                if linea is None:
                    continue
                record = self._spectrum_record_for_row(rw)
                yy=linea.get_ydata()
                factor = float(self.scs.text())
                scale = self._current_scale()
                raw_factor = factor ** 2 if scale == "Sqrt" else factor
                if record is not None:
                    record.y_linear = np.asarray(record.y_linear, dtype=float) * raw_factor
                    self._refresh_spectrum_record_display(record, scale=scale)
                else:
                    linea.set_ydata(yy*factor)
                affected.append(linea)
            valsc=self.sced.text()
            fvalsc=round(float(valsc)*float(self.scs.text()),4)
            self.sced.setText(str(fvalsc))
            self.update_template_markers_after_transform(affected_lines=affected, y_scale=float(self.scs.text()))
            self.canvas.draw()
        
    def meno(self):
        if (len(self.mplspect.selectedIndexes()) != 0):
            affected = []
            for ix in self.mplspect.selectedIndexes():
                rw=ix.row()
                linea = self._spectrum_line_for_row(rw)
                if linea is None:
                    continue
                record = self._spectrum_record_for_row(rw)
                xx=linea.get_xdata()
                linea.set_xdata(xx-float(self.shs.text()))
                if record is not None:
                    record.x_data = np.asarray(xx, dtype=float) - float(self.shs.text())
                affected.append(linea)
            valsh=self.shed.text()
            fvalsh=round(float(valsh)-float(self.shs.text()),4)
            self.shed.setText(str(fvalsh))
            self.update_template_markers_after_transform(affected_lines=affected, x_shift=-float(self.shs.text()))
            self.canvas.draw()
    
    def godown(self):
        if (len(self.mplspect.selectedIndexes()) != 0):
            affected = []
            for ix in self.mplspect.selectedIndexes():
                rw=ix.row()
                linea = self._spectrum_line_for_row(rw)
                if linea is None:
                    continue
                record = self._spectrum_record_for_row(rw)
                yy=linea.get_ydata()
                factor = float(self.scs.text())
                scale = self._current_scale()
                raw_factor = factor ** 2 if scale == "Sqrt" else factor
                if record is not None:
                    record.y_linear = np.asarray(record.y_linear, dtype=float) / raw_factor
                    self._refresh_spectrum_record_display(record, scale=scale)
                else:
                    linea.set_ydata(yy/factor)
                affected.append(linea)
            valsc=self.sced.text()
            fvalsc=round(float(valsc)/float(self.scs.text()),4)
            self.sced.setText(str(fvalsc))
            self.update_template_markers_after_transform(affected_lines=affected, y_scale=1.0/float(self.scs.text()))
            self.canvas.draw()
        
    def Rsh(self):
        affected = []
        for ix in self.mplspect.selectedIndexes():
            rw=ix.row()
            linea = self._spectrum_line_for_row(rw)
            if linea is None:
                continue
            record = self._spectrum_record_for_row(rw)
            xx=linea.get_xdata()
            valsh=self.shed.text()
            fvalsh=float(valsh)
            linea.set_xdata(xx-fvalsh)
            if record is not None:
                record.x_data = np.asarray(xx, dtype=float) - fvalsh
            affected.append(linea)
        self.update_template_markers_after_transform(affected_lines=affected, x_shift=-float(self.shed.text()))
        self.canvas.draw()
            
        self.shed.setText("0.00")    
        
    def Rsc(self):
        affected = []
        for ix in self.mplspect.selectedIndexes():
            rw=ix.row()
            linea = self._spectrum_line_for_row(rw)
            if linea is None:
                continue
            record = self._spectrum_record_for_row(rw)
            yy=linea.get_ydata()
            valsc=self.sced.text()
            fvalsc=float(valsc)
            scale = self._current_scale()
            raw_factor = fvalsc ** 2 if scale == "Sqrt" else fvalsc
            if record is not None:
                record.y_linear = np.asarray(record.y_linear, dtype=float) / raw_factor
                self._refresh_spectrum_record_display(record, scale=scale)
            else:
                linea.set_ydata(yy/fvalsc)
            affected.append(linea)
        self.update_template_markers_after_transform(affected_lines=affected, y_scale=1.0/float(self.sced.text()))
        self.canvas.draw()
            
        self.sced.setText("1.00")
        
    def populate(self):
        data = self.xrf_data

        size=len(data["DataXRF"])
        uniqueNames = [];
        self.comboBox.addItem("") 
        for i in range(0,size,1):  
            if(data["DataXRF"][i]["Element"] not in uniqueNames):
                uniqueNames.append(data["DataXRF"][i]["Element"]); 
        self.comboBox.addItems(uniqueNames) 
        self.comboBox_2.addItems(["Sqrt","Linear","Log"])
        self.oldScale = getattr(self.view_preferences, "scale", "Linear")

    def _apply_axes_style(self):
        self.fig.patch.set_facecolor("white")
        self.ax.set_facecolor("white")
        for spine in self.ax.spines.values():
            spine.set_linewidth(1.2)
            spine.set_color("#4a4a4a")
        self.ax.tick_params(direction="in", length=5, width=1.0, colors="#3a3a3a")

    def _apply_saved_view_preferences(self):
        prefs = getattr(self, "view_preferences", None)
        if prefs is None:
            return
        self.checkBox.setChecked(bool(prefs.grid_x))
        self.checkBox_2.setChecked(bool(prefs.grid_y))
        self.comboBox_2.setCurrentText(prefs.scale if prefs.scale in {"Linear", "Sqrt", "Log"} else "Linear")
        self.oldScale = prefs.scale if prefs.scale in {"Linear", "Sqrt", "Log"} else "Linear"
        self._apply_axes_style()
        self.changegrid()
        self.changescale()
        
    def changegrid(self):
        self.view_preferences.grid_x = self.checkBox.isChecked()
        self.view_preferences.grid_y = self.checkBox_2.isChecked()
        self._apply_axes_style()
        grid_kwargs = dict(which="major", linestyle="--", linewidth=0.5, alpha=0.5, color="#c0c0c0")
        if self.checkBox.isChecked():
            self.ax.xaxis.grid(True, **grid_kwargs)
        else:
            self.ax.xaxis.grid(False)
        if self.checkBox_2.isChecked():
            self.ax.yaxis.grid(True, **grid_kwargs)
        else:
            self.ax.yaxis.grid(False)
        self.canvas.draw()
        
    def Apri(self):
        self.mplspect.clear()
        self.ax.clear()
        self._apply_axes_style()
        self._clear_fit_overlay()
        self.clr()
        self.spectrum_records = []
        self.spectrum_records_by_id = {}
        self.spectrum_id_by_line = {}
        self._spectrum_id_counter = 0
        self.spectrum_lines = []
        self.current_identification = None
        self.current_identifications = []
        self.active_spectrum_id = None
        self.active_spectrum_line = None
        self.active_spectrum_x = np.array([], dtype=float)
        self.active_spectrum_y = np.array([], dtype=float)
        self.ax.set_xlabel("Energy (keV)", fontsize=12)
        self.ax.set_ylabel("Counts", fontsize=12)
        self.changegrid()
        self.opnfile()
        self.ax.autoscale(enable=True, axis='x', tight=True)
        self.canvas.draw()            
        
    def Aggiungi(self):
        self.changegrid()
        miny=self.ax.axes.get_ylim()[0]
        maxy=self.ax.axes.get_ylim()[1]
        minx=self.ax.axes.get_xlim()[0]
        maxx=self.ax.axes.get_xlim()[1]
        self.ax.set_xlabel("Energy (keV)")
        self.ax.set_ylabel("Counts")
        self.opnfile()
        self.current_identification = None
        self.current_identifications = []
        if (minx > 0) & (maxx > 1):
            self.ax.axes.set_xlim(xmin=minx, xmax=maxx)
            self.ax.axes.set_ylim(ymin=miny, ymax=maxy)
        self.canvas.draw()
            
    def Cancella(self):
        self.ax.clear()
        self._apply_axes_style()
        self._clear_fit_overlay()
        self.canvas.draw()
        self.comboBox.setCurrentText("")
        self.mplspect.clear()
        self.clr()
        self.spectrum_records = []
        self.spectrum_records_by_id = {}
        self.spectrum_id_by_line = {}
        self._spectrum_id_counter = 0
        self.spectrum_lines = []
        self.current_identification = None
        self.current_identifications = []
        self.active_spectrum_id = None
        self.active_spectrum_line = None
        self.active_spectrum_x = np.array([], dtype=float)
        self.active_spectrum_y = np.array([], dtype=float)

    def _set_last_spectrum_directory(self, directory):
        normalized = _normalize_directory_text(directory)
        if normalized:
            self.last_spectrum_directory = normalized
            set_last_spectrum_directory(self.options, normalized)
            return normalized
        fallback = _get_last_spectrum_directory_state(self.options)
        if fallback:
            self.last_spectrum_directory = fallback
            set_last_spectrum_directory(self.options, fallback)
            return fallback
        return ""

    def _current_last_spectrum_directory(self):
        current = _normalize_directory_text(getattr(self, "last_spectrum_directory", ""))
        if current:
            return current
        current = _get_last_spectrum_directory_state(self.options)
        if current:
            self.last_spectrum_directory = current
            set_last_spectrum_directory(self.options, current)
        return current

    def _spectrum_dialog_start_dir(self):
        current = _normalize_directory_text(getattr(self, "last_spectrum_directory", ""))
        if current:
            return current
        return os.getcwd()

    def restore_last_spectrum_directory(self):
        last_spectrum_directory = _normalize_directory_text(getattr(self, "last_spectrum_directory", ""))
        if not last_spectrum_directory:
            last_spectrum_directory = _get_last_spectrum_directory_state(self.options)
        if not last_spectrum_directory:
            return ""
        if not Path(last_spectrum_directory).is_dir():
            return ""
        try:
            os.chdir(last_spectrum_directory)
        except Exception:
            return ""
        self.last_spectrum_directory = last_spectrum_directory
        set_last_spectrum_directory(self.options, last_spectrum_directory)
        return last_spectrum_directory

    def Esci(self):
        self.close()

    def closeEvent(self, event):
        try:
            self._set_last_spectrum_directory(getattr(self, "last_spectrum_directory", ""))
            save_app_preferences(self.options, self.view_preferences)
        except Exception:
            pass
        event.accept()

# Initialize application preferences after all definitions.
GLOBAL_OPTIONS, GLOBAL_VIEW_PREFERENCES = load_app_preferences()


if __name__ == '__main__':
    import time
    app=QtWidgets.QApplication(sys.argv)
    splash_pix = QPixmap(str(BASE_DIR / 'pyXRF.png'))
    if splash_pix.isNull():
        splash_pix = QPixmap(400, 200)
        splash_pix.fill(Qt.white)
    splash = QSplashScreen(splash_pix)
    splash.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint)
    splash.setEnabled(True)
    center_on_primary_screen(splash, app)
    splash.show()
    splash.raise_()
    app.processEvents()
    start = time.monotonic()
    while time.monotonic() - start < 3.0:
        app.processEvents(QEventLoop.AllEvents, 50)
        time.sleep(0.01)
    main = Main()
    main.show()
    splash.finish(main)
    sys.exit(app.exec_())
