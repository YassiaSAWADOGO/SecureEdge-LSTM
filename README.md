# SecureEdge-LSTM

An end-to-end IoT system for collecting environmental data (temperature & humidity)
with encryption, cloud transmission, and LSTM-based prediction.

## How it works

1. An Arduino reads temperature and humidity from a DHT11 sensor
   and sends the data to the Raspberry Pi over I2C.
2. The Raspberry Pi encrypts the data and sends it to the cloud.
   After receiving 10 values, it puts the sensors to sleep and uses
   an LSTM model to predict the next 5 values.
3. The cloud (local machine) decrypts the data, stores it,
   and displays it on a Node-RED dashboard.

## Hardware

- Arduino UNO
- Raspberry Pi 4
- DHT11 sensor
- I2C wires
- LCD 16X2
- MQ-2 Sensor
- Photoresistance 


## Raspberry pi Connection

I connect to the Raspberry pi using the ssh protocol on the port 22: 

**ssh -p 22 groupe6@groupe6.local**

## Project structure

Arduino(Slave) --> Raspberry pi (Master and publisher) --> Cloud (Subscriber) --> Node-red Dashboard 
