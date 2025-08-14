import time
import numpy as np
import sounddevice as sd
import math
import threading
import random
import sys
from sortedcontainers import SortedDict
current_time = int(time.time())
random.seed(current_time + 2032456486)

# Constants
num = 10  # Define the number of bits for monitoring the channel
my_no = "10" # MAC address
SAMPLE_RATE = 44100  # Samples per second
DURATION = 0.5  # Duration of each bit (in seconds)
frequencies = {'0':600,'1':800,'!':1100,'$':1300,'~':1500}
DELAY_DURATION = 0.5  # Delay duration between bits (in seconds)

apna_tilda = False # Becomes true when the sender has sent its '~' indicating end of messages 
received_string = "" # String for storing the channel state for a while
received_messages = {} # Dictionary to store the messages received
input_queue = SortedDict() # A dictionary mapping from bitstring to receiver(s) in input.txt
outgoing_queue = SortedDict() # A similar dictionary but mapping bitstring to receiver(s) at runtime

# Print the received bitstrings
def print_messages(): 
    print("Here are the messages received:")
    for bitstring in received_messages:
        for sender in received_messages[bitstring]:
            print(bitstring," from ",sender)

# Set apna_tilda to true as we have sent ~ once already
def send_tilda():
    global apna_tilda
    if(not apna_tilda):
        send_audio('~')
        apna_tilda = True

# Moving item from input_queue to outgoing_queue for sending upon receiving trigger
def trigger_function():
    input("Press Enter to trigger message sending...\n")
    time.sleep(round(random.random()*15))
    bitstring, [receiver] = input_queue.peekitem(0)
    outgoing_queue[bitstring] = [receiver]
    del input_queue[bitstring]

# To check if the message has been received correctly and is according to the length mentioned in the RTS
def check(bitstring, bitstring_length):
    if(len(bitstring) != bitstring_length):
        return False
    for bit in bitstring:
        if bit not in ['0','1']:
            return False
    return True

# Function to generate a sine wave for a given frequency
def generate_sine_wave(frequency, duration, sample_rate):
    t = np.linspace(0, duration, int(sample_rate * duration), False)
    wave = np.sin(frequency * t * 2 * np.pi)
    return wave

# Function to generate silence
def generate_silence(duration, sample_rate):
    silence = np.zeros(int(sample_rate * duration))
    return silence

# Function to convert a bitstring to an audio signal with delays
def bitstring_to_audio_with_delay(bitstring):
    audio_signal = np.array([])
    for bit in bitstring:
        frequency = frequencies[bit]
        wave = generate_sine_wave(frequency, DURATION, SAMPLE_RATE)
        silence = generate_silence(DELAY_DURATION, SAMPLE_RATE)
        audio_signal = np.concatenate((audio_signal, wave, silence))
    return audio_signal

# Function to send audio (sending thread)
def send_audio(bitstring):
    audio_signal = bitstring_to_audio_with_delay(bitstring)
    audio_signal = audio_signal / np.max(np.abs(audio_signal))
    
    # Play the audio signal
    print("Sending", bitstring, "as audio...")
    sd.play(audio_signal, SAMPLE_RATE)
    sd.wait()  # Wait until the audio is done playing
    print("Audio transmission complete.")

# Function to record audio
def record_audio(duration, sample_rate=SAMPLE_RATE):
    print("Recording audio...")
    audio_signal = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype='float32')
    sd.wait()  # Wait until the recording is finished
    print("Recording complete.")
    return np.squeeze(audio_signal)

# Function to decode the received audio to a bitstring
def decode_audio_to_bitstring(audio_signal,expected_length, duration_per_bit=0.5, delay=0.5):
    bitstring = ""
    samples_per_bit = int(SAMPLE_RATE * (duration_per_bit + delay))
    num_bits = len(audio_signal) // samples_per_bit
    num_bits = min(num_bits,expected_length)

    # Define the frequency range for bit 0 and bit 1
    expected_freq_0 = (2*frequencies['0'] - 50, 2*frequencies['0'] + 50)
    expected_freq_1 = (2*frequencies['1'] - 50, 2*frequencies['1'] + 50)
    expected_tilda = (2*frequencies['~']-50,2*frequencies['~']+50)
    expected_mark = (2*frequencies['!']-50,2*frequencies['!']+50)
    expected_dollar = (2*frequencies['$']-50,2*frequencies['$']+50)
    
    for i in range(num_bits):
        start_idx = i * samples_per_bit
        end_idx = start_idx + int(SAMPLE_RATE * duration_per_bit)
        segment = audio_signal[start_idx:end_idx]

        # Perform FFT to detect the dominant frequency
        fft = np.abs(np.fft.fft(segment))[:len(segment) // 2]
        freqs = np.fft.fftfreq(len(fft), 1 / SAMPLE_RATE)[:len(segment) // 2]

        # Filter relevant frequencies (between 200 Hz and 1000 Hz)
        idx = np.where((freqs > 300) & (freqs < 3100))
        filtered_fft = fft[idx]
        filtered_freqs = freqs[idx]

        # Find the dominant frequency in the segment
        idx = np.argmax(filtered_fft)
        dominant_freq = filtered_freqs[idx]
        print(f"Detected Frequency: {dominant_freq}")

        # Map the dominant frequency to bit 0 or bit 1 based on the expected frequency ranges
        if expected_freq_0[0] <= dominant_freq <= expected_freq_0[1]:
            bitstring += '0'
        elif expected_freq_1[0] <= dominant_freq <= expected_freq_1[1]:
            bitstring += '1'
        elif expected_tilda[0] <= dominant_freq <= expected_tilda[1]:
            bitstring += '~'
        elif expected_mark[0] <= dominant_freq <= expected_mark[1]:
            bitstring += '!'
        elif expected_dollar[0] <= dominant_freq <= expected_dollar[1]:
            bitstring += '$'
        else:
            bitstring += '?'  # Stray frequencies
            
    return bitstring

# Function to receive and decode audio (receiving thread)
def receive_audio(bitstring_length):
    duration_per_bit = 0.5  # Duration of each bit in seconds
    delay = 0.5  # Delay between bits in seconds

    total_duration = bitstring_length * (duration_per_bit + delay)
    received_signal = record_audio(total_duration)
    
    decoded_bitstring = decode_audio_to_bitstring(received_signal,bitstring_length, duration_per_bit=duration_per_bit, delay=delay)
    return decoded_bitstring

# If multiple receivers mapped to a bitstring then set it to '00' to denote broadcast
def process_outgoing_queue():
    for bitstring in outgoing_queue:
        if(len(outgoing_queue[bitstring]) > 1):
            outgoing_queue[bitstring] = ["00"]

# Sending bitstring to receiver(s)        
def send(bitstring, receiver_no):
    outgoing_queue.pop(bitstring,None)
        
    l = bin(len(bitstring))[2:]

    # send my_no receiver_no and length of string to send in a 10 length message
    rts_message = '!' + my_no + receiver_no + (4-len(l))*'0'+ l +'!'
    
    print(f"Sending RTS: {rts_message}")
    send_audio(rts_message)
   
    # Sleep for enough time for other(s) because the maximum sense time is 15 among devices
    # the "rec" string in monitor_channel function for the device (with num = 15) can have at max 14 "?" at the end,
    # so it will start listening at most 14 units of time after sender finishes sending RTS (this is when the last 15th bit of "rec" string ended with RTS)
    time.sleep(14)
    print(f"Sending message: {bitstring}")
    

    send_audio(bitstring)
    if(receiver_no=="00"):
        receivers = ["01","10","11"]
        receivers.remove(my_no)
        
        for i in range(2):
            ack_length = 7  # Length of the acknowledgment message > ack length (6) as a buffer
            acknowledgment = receive_audio(ack_length)
            expected_ack = '$'+receivers[i]+my_no+'$'
            
            print(acknowledgment)
            if acknowledgment.find(expected_ack)!=-1:
                print(f"Acknowledgment received successfully from {receivers[i]}")
            else:
                print(f"Acknowledgment failed from {receivers[i]}")
                if(bitstring in outgoing_queue):
                    outgoing_queue[bitstring].append(receivers[i])
                else:
                    outgoing_queue[bitstring] = [receivers[i]]
                
    else:
        ack_length = 7  
        acknowledgment = receive_audio(ack_length)
        expected_ack = '$'+receiver_no+my_no+'$'
        
        print(acknowledgment)
        if acknowledgment.find(expected_ack)!=-1: 
            print("Acknowledgment received successfully.")
            return True
        else:
            print("Acknowledgment failed. Resending message...")
            if(bitstring in outgoing_queue): # Add the bitstring, receiver_no pair for which ack not received
                outgoing_queue[bitstring].append(receiver_no)
            else:
                outgoing_queue[bitstring] = [receiver_no]
            
    process_outgoing_queue()
    
    return bitstring not in outgoing_queue

# flag represents whether the device is at the highest priority to recieve
# flag_single represents if the device is the only one to receive
def receive(bitstring_length, sender_no, receiver_no, time_to_wait):
    flag = True
    flag_single = True
    if(receiver_no=="00"):
        receivers = ["01","10","11"]
        receivers.remove(sender_no)
        min_rec = min(receivers)
        flag = (my_no == min_rec)
        flag_single = False
        
    time.sleep(time_to_wait) # a wait time 
    decoded_bitstring = receive_audio(bitstring_length) # Audio received here
    print(decoded_bitstring," from ",sender_no)
    print(flag)
    
    if(not flag and not flag_single): # Wait for the higher priority one to send acknowledgement
        time.sleep(7)

    if(not check(decoded_bitstring, bitstring_length)): # if you don't receive the message properly
        time.sleep(7)
    else:
        ack = '$'+my_no+sender_no+'$'
        send_audio(ack)
        if decoded_bitstring in received_messages: # update the received_messages dictionary
            received_messages[decoded_bitstring].add(sender_no)
        else:
            received_messages[decoded_bitstring]={sender_no}

    if(flag and not flag_single): # higher priority node waiting for lower priority one 
        time.sleep(7)
    
def monitor_channel():
    global received_string
    global num
    while True:
        print(f"Monitoring channel for {num} bits...")
        
        rec = receive_audio(num) # monitor for num bits at a time
        print(f"Channel state: {rec}")
        received_string += rec
        
        # Keep only the last relevant part of the received string
        if num == 5:
            if len(received_string) == 20:
                received_string = received_string[num:]
        elif num == 10:
            if len(received_string) == 30:
                received_string = received_string[num:]
        elif num == 15:
            if len(received_string) == 45:
                received_string = received_string[num:]
        
        if rec == '?' * num:
            if(len(outgoing_queue)>0):
                bitstring, [receiver] = outgoing_queue.peekitem(0)
                process_sending(bitstring,receiver) #try to send if outgoing_queue non empty and channel clear
            elif(len(input_queue)==0): # just to mark end
                send_tilda()
        
        idx = received_string.find('!')
        if idx == -1 or len(received_string[idx:]) < 10:
            continue
        print(received_string[idx:idx+10])
        
        if ('?' in received_string[idx+1:idx+9]) or (received_string[idx+9] != '!') or ('!' in received_string[idx+1:idx+9]):
            # len(received_string) - (idx + 10) is the number of ? marks received after last !
            # at least 14 wait should be there
            # 7 sleep extra for acknowledgement and data in min case (1 bit data from sender and 6 bits ack)
            time.sleep(14 - len(received_string) + (idx + 10) + 7)
            # Handle message reception based on receiver
        elif (received_string[idx+1:idx+3]!=my_no) and (received_string[idx+3:idx+5] == "00" or received_string[idx+3:idx+5] == my_no):
            #len, sender, receiver(s), 14 wait after RTS
            receive(int(received_string[idx+5:idx+9], 2), received_string[idx+1:idx+3], received_string[idx+3:idx+5], 14 - len(received_string) + (idx + 10))
        else:
            # If the message isn't for this node, sleep to let others communicate
            time.sleep(14 - len(received_string) + (idx + 10) + int(received_string[idx+5:idx+9], 2) + 7)
        
        received_string = ""
        
def convert_to_binary(address):
    if(address=="0"):
        return "00"
    elif(address=="1"):
        return "01"
    elif(address=="2"):
        return "10"
    elif(address=="3"):
        return "11"

def process_sending(bitstring, receiver):
    # Try sending the message now
    if receiver == "00":
        print("Broadcasting message...")
        if send(bitstring, "00"):
            print("Broadcast successful.")
            if(len(input_queue)>0):
                # Wait for trigger to send data
                trigger_thread = threading.Thread(target=trigger_function)
                trigger_thread.daemon = True
                trigger_thread.start()
        else:
            print("Resending...")
    else:
        print(f"Sending to receiver {receiver}...")
        if send(bitstring, receiver):
            print("Message sent successfully.")
            if(len(input_queue)>0):
                trigger_thread = threading.Thread(target=trigger_function)
                trigger_thread.daemon = True
                trigger_thread.start()
        else:
            print("Resending...")
    

def main():
    # Get the bitstring and receiver from the user at the start
    with open('input.txt', 'r') as file:
        for line in file:
            line = line.strip()
            bitstring,receiver = line.split()
            if(receiver!="-1"):
                input_queue[bitstring] = [convert_to_binary(receiver)]

    # Start the trigger input thread
    trigger_thread = threading.Thread(target=trigger_function)
    trigger_thread.daemon = True
    trigger_thread.start()
    
    try:
        monitor_channel()
    except KeyboardInterrupt:
        print("Main thread interrupted")
        print_messages()
        sys.exit(0)
        
    print_messages()

if __name__ == "__main__":
    main()
