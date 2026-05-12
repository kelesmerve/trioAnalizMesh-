# Wireless ESP32 Mesh Network Analyzer

## Project Overview
This project was developed as the term project for the **CENG473 Intro. to Wireless and Mobile Networks** course in the Computer Engineering department. It provides a comprehensive set of tools and scripts for building, monitoring, and analyzing a wireless mesh network.

The system is designed to operate using **3 ESP32 microcontrollers** forming a mesh topology, specifically using the **TrioAnalizMesh** architecture. One of the ESP32 nodes acts as a bridge, collecting network metrics from the other nodes in the mesh and forwarding them to a computer via a serial connection for real-time analysis, logging, and visualization.

## Hardware Requirements
- 3 x ESP32 Microcontrollers
- Micro-USB cables for programming and data transfer
- A computer to run the data collection and visualization stack

## Project Structure
- arduino/TrioAnalizMesh/: Contains the Arduino sketch files required to program the 3 ESP32 nodes to form the mesh network.
- data/: Directory for storing CSV output files containing network performance metrics such as latency, jitter, RTT, hop count, active nodes, throughput, and RSSI.
- docker-compose.yml: Docker configuration for running InfluxDB (time-series database) and Grafana (dashboard) for real-time data visualization.
- wireless.py: A Python script that reads serial data from the ESP32 bridge node, parses the metrics, saves them locally to CSV files in the data folder, and forwards them to InfluxDB.

## Installation and Usage

### 1. Hardware Setup (TrioAnalizMesh)
Upload the Arduino sketch found in the `arduino/TrioAnalizMesh/` directory to all 3 of your ESP32 microcontrollers. Ensure they are powered on so they can establish the mesh network. Keep the bridge node connected to your computer's USB port to read the serial data.

### 2. Software Requirements
Make sure you have the following installed on your system:
- Python 3.x
- Docker and Docker Compose

Install the necessary Python dependencies:
```bash
pip install pyserial influxdb-client
```

### 3. Starting the Visualization Stack
Navigate to the root of the project directory and start the InfluxDB and Grafana containers:
```bash
docker-compose up -d
```

### 4. Running the Data Collector
Before running the script, open `wireless.py` and ensure the `SERIAL_PORT` variable matches the COM port of your connected ESP32 bridge node (e.g., "COM7").

Run the data collection script:
```bash
python wireless.py
```
The script will output the network metrics to the console, save them into the `data/` directory as CSV files, and stream them to InfluxDB for visualization in your Grafana dashboards.
