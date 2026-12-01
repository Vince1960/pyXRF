# pyXRF

![pyXRF logo](pyXRF.png)

**Python-based software for X-ray fluorescence spectroscopy and quantitative elemental analysis**

Version 1.0.0

Developed by Vincenzo Palleschi  
ICCOM-CNR, Pisa, Italy

## Overview

pyXRF is a Python-based software package for the visualization,
processing, interpretation, and quantitative analysis of X-ray
fluorescence (XRF) spectra.

The software provides a graphical environment integrating conventional
spectral analysis tools with quantitative elemental analysis based on
the Fundamental Parameters (FP) method.

pyXRF has been developed primarily for scientific research, education,
and applications in analytical chemistry, materials science,
archaeometry, and cultural heritage.

## Main features

### Spectral analysis

- Import and visualization of XRF spectra
- Simultaneous visualization of multiple spectra
- Identification of characteristic X-ray emission lines
- Identification of escape peaks and sum peaks
- Energy alignment of spectra
- Spectrum averaging
- Gaussian peak fitting
- Template-based spectral fitting
- Multiple spectrum fitting
- Batch spectrum conversion
- Export of analytical results to CSV and Excel files

### Quantitative analysis

- Fundamental Parameters (FP) calculations
- Modelling of the primary X-ray tube spectrum
- Calculation of detector efficiency
- X-ray attenuation calculations
- Matrix absorption corrections
- Configurable instrumental and geometrical parameters
- Integration with the xraylib atomic database
- Instrument configuration options for the Bruker ELIO XRF spectrometer

## Installation

Clone the repository:

    git clone https://github.com/Vince1960/pyXRF.git
    cd pyXRF

Create a Python virtual environment:

    python3 -m venv .venv
    source .venv/bin/activate

Install the required dependencies:

    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

Start the application:

    python pyXRF.py

The software and its dependencies have been tested under Linux
with Python 3.12.3.

## Dependencies

- PyQt5 5.15.10
- NumPy 1.26.4
- Matplotlib 3.6.3
- SciPy 1.11.4
- openpyxl 3.1.2
- xraylib 4.2.1

## Instrument configuration

The application automatically generates a local configuration file
(pyXRF.ini) upon first execution.

Instrumental parameters can be modified through the graphical
user interface.

The default parameters provided for the Bruker ELIO spectrometer
are intended as starting values for instrument modelling.
They should not be regarded as manufacturer-certified specifications
or as a universally validated instrument configuration.

Users should independently verify the instrumental parameters
and validate quantitative results using appropriate reference materials.

## Experimental datasets

Experimental spectra, reference datasets, and fitting templates
are not included in this software distribution.

Dedicated datasets and tutorials may be distributed separately
in future releases.

## Scientific considerations

The accuracy of quantitative FP analysis depends on the adequacy
of the physical model, the instrumental configuration, the quality
of the spectral fitting, and the characteristics of the analyzed sample.

Quantitative results should be independently validated before
being used for scientific conclusions or analytical decisions.

## Automated tests

To run the automated tests:

    QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v

The current tests cover spectrum conversion and configuration
file management.

## License

pyXRF is distributed under the pyXRF Academic Non-Commercial
License (ANCL) v1.0.

The source code is available for scientific research, teaching,
and other non-commercial purposes.

Commercial use requires prior written authorization from the author.

See the LICENSE file for the complete license terms.

## Citation

If you use pyXRF in scientific research, please cite the software.

Citation metadata are provided in the CITATION.cff file.

## Related software

pyLIBS: Python-based software for Laser-Induced Breakdown Spectroscopy.

https://github.com/Vince1960/pyLIBS

## Author

Vincenzo Palleschi  
Laboratory of Laser and Applied Spectroscopy  
ICCOM-CNR, Pisa, Italy

Copyright (c) 2026 Vincenzo Palleschi.
